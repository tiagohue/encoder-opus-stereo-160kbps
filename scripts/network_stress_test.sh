#!/bin/bash
# =============================================================================
# Teste de Estresse de Rede — Encoder Opus Stereo 160kbps
# =============================================================================
#
# Simula perda de pacotes usando tc/netem para testar a resiliência do FEC
# do codec Opus sob condições adversas de rede.
#
# IMPORTANTE: Este script aplica netem em TODAS as interfaces de rede
# relevantes (lo + interface padrão) para garantir que o tráfego WebRTC
# seja afetado independente de qual candidato ICE foi eleito.
#
# Uso:
#   sudo ./network_stress_test.sh start [porcentagem]
#   sudo ./network_stress_test.sh stop
#   sudo ./network_stress_test.sh status
#
# Exemplos:
#   sudo ./network_stress_test.sh start 5     # 5% de perda (padrão da avaliação)
#   sudo ./network_stress_test.sh start 20    # 20% de perda (teste severo)
#   sudo ./network_stress_test.sh stop         # Remove todas as regras
# =============================================================================

set -euo pipefail

COMMAND=${1:-help}
LOSS=${2:-5}

# Cores para output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

# ---- Verificação de root (exceto para help) ----
if [ "$COMMAND" != "help" ] && [ "$EUID" -ne 0 ]; then
  echo -e "${RED}❌ Por favor, rode este script como root (sudo).${NC}"
  exit 1
fi

# ---- Detectar interface de rede padrão ----
detect_default_iface() {
    local iface
    iface=$(ip route show default 2>/dev/null | awk '{print $5; exit}')
    echo "${iface:-eth0}"
}

DEFAULT_IFACE=$(detect_default_iface)

# ---- Listar todas as interfaces que precisam de netem ----
# WebRTC pode usar lo (localhost) ou a interface de rede real, dependendo
# do candidato ICE eleito. Aplicamos em ambas para garantir.
get_target_ifaces() {
    echo "lo"
    if [ "$DEFAULT_IFACE" != "lo" ]; then
        echo "$DEFAULT_IFACE"
    fi
}

# ---- Verificar se a interface tem qdisc raiz que suporta netem ----
has_mq_qdisc() {
    local iface=$1
    tc qdisc show dev "$iface" 2>/dev/null | head -1 | grep -q "qdisc mq\|qdisc pfifo_fast"
}

# ---- Detectar se a interface usa mq (Multi-Queue) qdisc ----
has_mq_root() {
    local iface=$1
    tc qdisc show dev "$iface" 2>/dev/null | head -1 | grep -q "qdisc mq"
}

# ---- Descobrir os bands/filhos do mq ----
get_mq_children() {
    local iface=$1
    # Extrai os parent indices (:1, :2, ..., :8) das filas filhas do mq
    tc qdisc show dev "$iface" 2>/dev/null | grep -oP 'parent :\K[0-9]+' | sort -un
}

# ---- Aplicar netem numa interface ----
apply_netem() {
    local iface=$1
    local loss=$2

    echo -e "${CYAN}  → Interface: $iface${NC}"

    if has_mq_root "$iface"; then
        # Interface com mq (Multi-Queue) — ex: eth0 no WSL
        # NÃO podemos substituir o root mq, senão destruímos o gerenciamento
        # de filas de hardware e causamos perda muito maior que a configurada.
        # Em vez disso, substituímos cada fila filha (pfifo_fast) por netem.
        local children
        children=$(get_mq_children "$iface")
        
        if [ -z "$children" ]; then
            echo -e "${YELLOW}    ⚠ Nenhuma fila filha encontrada no mq, tentando replace root...${NC}"
            tc qdisc replace dev "$iface" root netem loss "${loss}%"
        else
            local count=0
            for band in $children; do
                tc qdisc replace dev "$iface" parent ":${band}" handle "${band}0:" netem loss "${loss}%" 2>/dev/null && count=$((count+1))
            done
            echo -e "${GREEN}    ✓ netem loss ${loss}% aplicado em ${count} filas do mq${NC}"
        fi
    else
        # Interface simples (lo, etc.) — netem direto no root
        tc qdisc del dev "$iface" root 2>/dev/null || true
        tc qdisc add dev "$iface" root netem loss "${loss}%"
        echo -e "${GREEN}    ✓ netem loss ${loss}% aplicado (root)${NC}"
    fi

    # Verificar se funcionou
    local check
    check=$(tc qdisc show dev "$iface" 2>/dev/null | grep netem || true)
    if [ -z "$check" ]; then
        echo -e "${RED}    ✗ FALHA: netem não aparece no qdisc da interface${NC}"
        return 1
    fi
}

# ---- Remover netem de uma interface ----
remove_netem() {
    local iface=$1

    echo -e "${CYAN}  → Interface: $iface${NC}"

    if ! tc qdisc show dev "$iface" 2>/dev/null | grep -q netem; then
        echo -e "${YELLOW}    - Sem netem ativo (nada a remover)${NC}"
        return
    fi

    if has_mq_root "$iface"; then
        # Restaurar fq_codel (qdisc padrão das filas do mq) removendo netem
        local children
        children=$(get_mq_children "$iface")
        local count=0
        for band in $children; do
            tc qdisc del dev "$iface" parent ":${band}" handle "${band}0:" 2>/dev/null && count=$((count+1))
        done
        echo -e "${GREEN}    ✓ netem removido de ${count} filas (restaurado padrão)${NC}"
    else
        tc qdisc del dev "$iface" root 2>/dev/null || true
        echo -e "${GREEN}    ✓ netem removido${NC}"
    fi
}

# ---- Mostrar status de uma interface ----
show_status() {
    local iface=$1

    echo -e "${CYAN}  Interface: $iface${NC}"
    local qdisc_info
    qdisc_info=$(tc qdisc show dev "$iface" 2>/dev/null)

    if echo "$qdisc_info" | grep -q netem; then
        local loss_pct
        loss_pct=$(echo "$qdisc_info" | grep netem | grep -oP 'loss \K[0-9.]+%' || echo "?")
        echo -e "${RED}    🔴 NETEM ATIVO — perda: ${loss_pct}${NC}"
    else
        echo -e "${GREEN}    🟢 Normal (sem netem)${NC}"
    fi
    echo "    $qdisc_info" | head -3
}

# ---- Carregar módulo netem se necessário ----
load_netem_module() {
    if ! lsmod | grep -q sch_netem; then
        echo -e "${YELLOW}Carregando módulo sch_netem...${NC}"
        modprobe sch_netem 2>/dev/null || true
    fi
}

# ---- Validação rápida: ping localhost para confirmar que netem funciona ----
validate_netem() {
    echo ""
    echo -e "${YELLOW}Validando que netem está funcionando (ping localhost)...${NC}"
    
    # Faz 20 pings rápidos e conta os perdidos
    local result
    result=$(ping -c 20 -i 0.1 -W 1 127.0.0.1 2>&1 | tail -2)
    echo "  $result"
    
    local loss_detected
    loss_detected=$(echo "$result" | grep -oP '[0-9.]+(?=% packet loss)' || echo "0")
    
    if (( $(echo "$loss_detected > 0" | bc -l 2>/dev/null || echo 0) )); then
        echo -e "${GREEN}  ✅ Perda de pacotes confirmada: ${loss_detected}%${NC}"
    else
        echo -e "${YELLOW}  ⚠️  Nenhuma perda detectada nos pings. Com perdas baixas (5%), pode${NC}"
        echo -e "${YELLOW}     ser necessário mais pacotes para observar. Mas netem ESTÁ ativo.${NC}"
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

    echo -e "${CYAN}Interface padrão detectada: ${DEFAULT_IFACE}${NC}"
    echo -e "${CYAN}Aplicando netem em todas as interfaces relevantes:${NC}"
    echo ""

    FAIL=0
    for iface in $(get_target_ifaces); do
        apply_netem "$iface" "$LOSS" || FAIL=1
    done

    echo ""
    if [ $FAIL -eq 0 ]; then
        echo -e "${GREEN}✅ Estresse de rede ativado com sucesso!${NC}"
        echo -e "${GREEN}   Perda: ${LOSS}% em interfaces: lo + ${DEFAULT_IFACE}${NC}"
        validate_netem
    else
        echo -e "${RED}❌ Houve falhas ao aplicar netem. Verifique as mensagens acima.${NC}"
    fi

    echo ""
    echo -e "${YELLOW}Para remover: sudo $0 stop${NC}"
    ;;

  stop)
    echo ""
    echo -e "${CYAN}Removendo netem de todas as interfaces...${NC}"
    echo ""

    for iface in $(get_target_ifaces); do
        remove_netem "$iface"
    done

    echo ""
    echo -e "${GREEN}✅ Rede normalizada.${NC}"
    ;;

  status)
    echo ""
    echo -e "${CYAN}Status das interfaces de rede:${NC}"
    echo ""

    for iface in $(get_target_ifaces); do
        show_status "$iface"
        echo ""
    done
    ;;

  help|*)
    echo ""
    echo "Teste de Estresse de Rede — Encoder Opus Stereo"
    echo ""
    echo "Uso: sudo $0 {start|stop|status} [porcentagem_perda]"
    echo ""
    echo "  start [%]  Aplica perda de pacotes (padrão: 5%)"
    echo "  stop       Remove todas as regras de perda"
    echo "  status     Mostra o estado atual das interfaces"
    echo ""
    echo "Exemplos:"
    echo "  sudo $0 start 5      # 5% de perda (requisito da avaliação)"
    echo "  sudo $0 start 20     # 20% de perda (teste severo)"
    echo "  sudo $0 stop         # Volta ao normal"
    echo ""
    echo "Interfaces afetadas: lo + $(detect_default_iface)"
    echo ""
    exit 1
    ;;
esac
