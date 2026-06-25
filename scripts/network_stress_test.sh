#!/bin/bash
# =============================================================================
# Teste de Estresse de Rede — Encoder Opus Stereo 160kbps
# =============================================================================
#
# Simula perda de pacotes usando tc/netem para testar a resiliência do FEC
# do codec Opus sob condições adversas de rede.
#
# Aplica netem APENAS na interface de rede padrão (eth0), onde o tráfego
# WebRTC (UDP/DTLS-SRTP) realmente trafega. NÃO aplica em lo para não
# disruptar o canal de sinalização WebSocket (TCP).
#
# Uso:
#   sudo ./scripts/network_stress_test.sh start [porcentagem]
#   sudo ./scripts/network_stress_test.sh stop
#   sudo ./scripts/network_stress_test.sh status
#
# Exemplos:
#   sudo ./scripts/network_stress_test.sh start 5    # 5% (requisito da avaliação)
#   sudo ./scripts/network_stress_test.sh stop        # Remove regras
# =============================================================================

set -euo pipefail

COMMAND=${1:-help}
LOSS=${2:-5}

# Cores
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

# ---- Verificação de root (exceto para help) ----
if [ "$COMMAND" != "help" ] && [ "$EUID" -ne 0 ]; then
  echo -e "${RED}❌ Por favor, rode este script como root (sudo).${NC}"
  exit 1
fi

# ---- Detectar interface de rede padrão ----
detect_default_iface() {
    ip route show default 2>/dev/null | awk '{print $5; exit}'
}

IFACE=$(detect_default_iface)
IFACE=${IFACE:-eth0}

# ---- Carregar módulo netem se necessário ----
load_netem_module() {
    if ! lsmod 2>/dev/null | grep -q sch_netem; then
        modprobe sch_netem 2>/dev/null || true
    fi
}

# ---- Aplicar netem ----
apply_netem() {
    local iface=$1
    local loss=$2

    # Limpar qualquer netem anterior primeiro
    remove_netem "$iface" 2>/dev/null || true

    # Detectar se tem mq (Multi-Queue) como root — comum em eth0 no WSL
    if tc qdisc show dev "$iface" 2>/dev/null | head -1 | grep -q "qdisc mq"; then
        # Com mq: substituir cada fila filha por netem
        # Tenta os bands 1 a 16 (mq pode ter de 2 a 16 filas)
        local count=0
        for band in $(seq 1 16); do
            if tc qdisc replace dev "$iface" parent ":${band}" netem loss "${loss}%" 2>/dev/null; then
                count=$((count + 1))
            fi
        done

        if [ $count -gt 0 ]; then
            echo -e "${GREEN}  ✓ netem loss ${loss}% aplicado em ${count} filas de $iface (preservando mq)${NC}"
        else
            # Fallback: substituir root se nenhuma fila filha funcionou
            echo -e "${YELLOW}  ⚠ Sem filas mq, usando replace root...${NC}"
            tc qdisc replace dev "$iface" root netem loss "${loss}%"
            echo -e "${GREEN}  ✓ netem loss ${loss}% aplicado em $iface (root)${NC}"
        fi
    else
        # Sem mq: aplicar direto no root
        tc qdisc del dev "$iface" root 2>/dev/null || true
        tc qdisc add dev "$iface" root netem loss "${loss}%"
        echo -e "${GREEN}  ✓ netem loss ${loss}% aplicado em $iface (root)${NC}"
    fi

    # Verificar
    if ! tc qdisc show dev "$iface" 2>/dev/null | grep -q netem; then
        echo -e "${RED}  ✗ FALHA: netem não aparece no qdisc de $iface${NC}"
        return 1
    fi
}

# ---- Remover netem ----
remove_netem() {
    local iface=$1

    if ! tc qdisc show dev "$iface" 2>/dev/null | grep -q netem; then
        echo -e "${YELLOW}  - $iface: sem netem ativo${NC}"
        return 0
    fi

    # Detectar mq
    if tc qdisc show dev "$iface" 2>/dev/null | head -1 | grep -q "qdisc mq"; then
        # Remover netem de cada fila (restaura o qdisc padrão automaticamente)
        local count=0
        for band in $(seq 1 16); do
            if tc qdisc del dev "$iface" parent ":${band}" 2>/dev/null; then
                count=$((count + 1))
            fi
        done
        echo -e "${GREEN}  ✓ $iface: netem removido de ${count} filas${NC}"
    else
        tc qdisc del dev "$iface" root 2>/dev/null || true
        echo -e "${GREEN}  ✓ $iface: netem removido${NC}"
    fi
}

# ---- Status ----
show_status() {
    local iface=$1
    local qinfo
    qinfo=$(tc qdisc show dev "$iface" 2>/dev/null)

    echo -e "${CYAN}  Interface: $iface${NC}"
    if echo "$qinfo" | grep -q netem; then
        local loss_pct
        loss_pct=$(echo "$qinfo" | grep netem | head -1 | grep -oP 'loss \K[0-9.]+%' || echo "?")
        echo -e "${RED}    🔴 NETEM ATIVO — perda: ${loss_pct}${NC}"
    else
        echo -e "${GREEN}    🟢 Normal (sem netem)${NC}"
    fi
    echo "$qinfo" | head -3 | sed 's/^/    /'
}

# ---- Validação com ping ----
validate_netem() {
    local iface=$1
    echo ""
    echo -e "${YELLOW}Validando perda de pacotes (50 pings pela interface $iface)...${NC}"

    # Pega o IP da interface para pingar por ela
    local ip
    ip=$(ip -4 addr show dev "$iface" 2>/dev/null | grep -oP 'inet \K[0-9.]+' | head -1)

    if [ -z "$ip" ]; then
        echo -e "${YELLOW}  ⚠ Não foi possível determinar o IP de $iface para validação${NC}"
        return
    fi

    local result
    result=$(ping -c 50 -i 0.05 -W 1 "$ip" 2>&1 | tail -2)
    echo "  $result"

    local loss_detected
    loss_detected=$(echo "$result" | grep -oP '[0-9.]+(?=% packet loss)' || echo "0")

    if [ "$loss_detected" != "0" ]; then
        echo -e "${GREEN}  ✅ Perda de pacotes confirmada: ${loss_detected}%${NC}"
    else
        echo -e "${GREEN}  ✅ netem ativo (amostra pequena pode não ter capturado perda)${NC}"
    fi
}

# =============================================================================
# MAIN
# =============================================================================

case "$COMMAND" in
  start)
    echo ""
    echo -e "${YELLOW}╔══════════════════════════════════════════════════════════╗${NC}"
    echo -e "${YELLOW}║  TESTE DE ESTRESSE DE REDE — ${LOSS}% de perda de pacotes   ║${NC}"
    echo -e "${YELLOW}╚══════════════════════════════════════════════════════════╝${NC}"
    echo ""

    load_netem_module

    echo -e "${CYAN}Interface de rede: ${IFACE}${NC}"
    echo -e "${CYAN}(lo NÃO afetada — sinalização WebSocket preservada)${NC}"
    echo ""

    if apply_netem "$IFACE" "$LOSS"; then
        echo ""
        echo -e "${GREEN}✅ Estresse de rede ativado!${NC}"
        validate_netem "$IFACE"
    else
        echo ""
        echo -e "${RED}❌ Falha ao aplicar netem.${NC}"
    fi

    echo ""
    echo -e "${YELLOW}Para remover: sudo $0 stop${NC}"
    ;;

  stop)
    echo ""
    echo -e "${CYAN}Removendo netem...${NC}"
    # Remove de ambas por segurança (caso lo tenha ficado de uma versão anterior)
    remove_netem "lo" 2>/dev/null || true
    remove_netem "$IFACE"
    echo ""
    echo -e "${GREEN}✅ Rede normalizada.${NC}"
    ;;

  status)
    echo ""
    echo -e "${CYAN}Status das interfaces:${NC}"
    echo ""
    show_status "lo"
    echo ""
    show_status "$IFACE"
    echo ""
    ;;

  help|*)
    echo ""
    echo "Teste de Estresse de Rede — Encoder Opus Stereo"
    echo ""
    echo "Uso: sudo $0 {start|stop|status} [porcentagem_perda]"
    echo ""
    echo "  start [%]  Aplica perda de pacotes (padrão: 5%)"
    echo "  stop       Remove todas as regras"
    echo "  status     Mostra o estado atual"
    echo ""
    echo "Exemplos:"
    echo "  sudo $0 start 5      # 5% de perda (requisito da avaliação)"
    echo "  sudo $0 stop         # Volta ao normal"
    echo ""
    echo "Interface afetada: ${IFACE:-eth0} (lo preservada para sinalização)"
    echo ""
    exit 1
    ;;
esac
