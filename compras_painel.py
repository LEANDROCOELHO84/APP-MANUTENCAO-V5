"""
Painel avançado de Compras — critérios de solicitação, filtros,
calendário de entregas, análise de preço e controle de pagamento.

Base: anotações do usuário + boas práticas de procurement
(requisição padronizada, filtros por categoria/CC, PPV/média de preço,
prazo de pagamento, previsão de entrega, tarefas do dia).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pandas as pd
import streamlit as st

# Critérios de prioridade (solicitação organizada)
CRITERIOS_PRIORIDADE = {
    "Crítica": "Parada de produção / segurança — ação imediata",
    "Alta": "Risco de parada em até 48h ou peça crítica",
    "Média": "Manutenção programada / reposição de estoque",
    "Baixa": "Melhoria, sobressalente não urgente",
}

CATEGORIAS_COMPRA = [
    "Peças mecânicas",
    "Elétrica / eletrônica",
    "Pneumática / hidráulica",
    "Consumíveis",
    "Ferramentas",
    "EPIs / segurança",
    "Serviços externos",
    "Frota / veículos",
    "TI / escritório",
    "Outros",
]

FORMAS_PAGAMENTO = [
    "Boleto 30 DDL",
    "Boleto 45 DDL",
    "Boleto 60 DDL",
    "PIX à vista",
    "Cartão",
    "Depósito",
    "A combinar",
]


def _parse_data(s) -> datetime | None:
    if not s:
        return None
    t = str(s).strip()
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d",
        "%d/%m/%Y",
        "%d/%m/%Y %H:%M",
        "%Y-%m-%dT%H:%M:%S",
    ):
        try:
            return datetime.strptime(t[:19], fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(t.replace("Z", "")[:19])
    except Exception:
        return None


def metricas_compras(compras: list[dict]) -> dict[str, Any]:
    abertos = ("Pendente", "Em Cotação", "Aguardando retorno do fornecedor", "Aprovada")
    n_abertas = sum(1 for c in compras if (c.get("status") or "") in abertos)
    n_rec = sum(1 for c in compras if (c.get("status") or "") == "Recebida")
    n_rej = sum(1 for c in compras if (c.get("status") or "") == "Rejeitada")
    n_improd = sum(1 for c in compras if int(c.get("finalizado_improdutivo") or 0) == 1)
    valores = [float(c.get("valor_item") or 0) for c in compras if float(c.get("valor_item") or 0) > 0]
    gasto = sum(valores)
    media = (gasto / len(valores)) if valores else 0.0
    # Previsões próximas 7 dias
    hoje = datetime.now().date()
    entregas_7d = 0
    atrasadas = 0
    for c in compras:
        if (c.get("status") or "") not in ("Aprovada", "Em Cotação", "Aguardando retorno do fornecedor"):
            continue
        dt = _parse_data(c.get("data_previsao_entrega") or c.get("prazo_recebimento"))
        if not dt:
            continue
        d = dt.date()
        if d < hoje:
            atrasadas += 1
        elif d <= hoje + timedelta(days=7):
            entregas_7d += 1
    return {
        "abertas": n_abertas,
        "recebidas": n_rec,
        "rejeitadas": n_rej,
        "improdutivas": n_improd,
        "gasto": gasto,
        "media_preco": media,
        "entregas_7d": entregas_7d,
        "atrasadas": atrasadas,
        "com_valor": len(valores),
    }


def analise_media_precos(compras: list[dict]) -> pd.DataFrame:
    """Média de preço por item (controle de preço de compras)."""
    rows = []
    for c in compras:
        nome = (c.get("item_nome") or "").strip()
        val = float(c.get("valor_item") or 0)
        if not nome or val <= 0:
            continue
        if (c.get("status") or "") not in ("Aprovada", "Recebida", "Em Cotação"):
            continue
        rows.append(
            {
                "item": nome.lower(),
                "item_display": nome,
                "valor": val,
                "data": c.get("data_solicitacao") or "",
                "fornecedor": c.get("fornecedor_escolhido") or "",
                "status": c.get("status") or "",
            }
        )
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows)
    g = (
        df.groupby("item", as_index=False)
        .agg(
            item_display=("item_display", "first"),
            qtd=("valor", "count"),
            media=("valor", "mean"),
            minimo=("valor", "min"),
            maximo=("valor", "max"),
            ultimo=("valor", "last"),
        )
        .sort_values("qtd", ascending=False)
    )
    g["variacao_%"] = ((g["ultimo"] - g["media"]) / g["media"] * 100).round(1)
    return g


def filtrar_compras(
    compras: list[dict],
    statuses: list[str] | None,
    busca: str,
    categoria: str | None,
    empreendimento: str | None,
    prioridade: str | None,
    departamento: str | None,
) -> list[dict]:
    out = list(compras)
    if statuses:
        out = [c for c in out if (c.get("status") or "Pendente") in statuses]
    if busca and busca.strip():
        q = busca.strip().lower()
        out = [
            c
            for c in out
            if q in str(c.get("item_nome") or "").lower()
            or q in str(c.get("chamado_id") or "").lower()
            or q in str(c.get("equipamento") or "").lower()
            or q in str(c.get("solicitante") or "").lower()
            or q in str(c.get("empreendimento") or "").lower()
            or q in str(c.get("categoria") or "").lower()
            or q in str(c.get("motivo") or "").lower()
        ]
    if categoria and categoria != "(todas)":
        out = [c for c in out if (c.get("categoria") or "") == categoria]
    if empreendimento and empreendimento != "(todos)":
        out = [c for c in out if (c.get("empreendimento") or "") == empreendimento]
    if prioridade and prioridade != "(todas)":
        out = [c for c in out if (c.get("prioridade") or "") == prioridade]
    if departamento and departamento != "(todos)":
        out = [c for c in out if (c.get("departamento") or "") == departamento]
    return out


def calendario_tarefas(compras: list[dict], dias: int = 14) -> list[dict]:
    """Entregas e prazos nos próximos N dias + atrasadas."""
    hoje = datetime.now().date()
    limite = hoje + timedelta(days=dias)
    tarefas = []
    for c in compras:
        stt = c.get("status") or ""
        if stt in ("Recebida", "Rejeitada"):
            continue
        if int(c.get("finalizado_improdutivo") or 0) == 1:
            continue
        dt = _parse_data(c.get("data_previsao_entrega") or c.get("prazo_recebimento"))
        if not dt:
            # Sem data: tarefa de definir previsão se aprovada/em cotação
            if stt in ("Aprovada", "Em Cotação", "Aguardando retorno do fornecedor"):
                tarefas.append(
                    {
                        "quando": hoje,
                        "tipo": "definir_previsao",
                        "label": f"Definir previsão — #{c.get('id')} {c.get('item_nome')}",
                        "compra": c,
                        "atrasada": False,
                    }
                )
            continue
        d = dt.date()
        if d < hoje:
            tarefas.append(
                {
                    "quando": d,
                    "tipo": "atrasada",
                    "label": f"ENTREGA ATRASADA — #{c.get('id')} {c.get('item_nome')}",
                    "compra": c,
                    "atrasada": True,
                }
            )
        elif d <= limite:
            tarefas.append(
                {
                    "quando": d,
                    "tipo": "entrega",
                    "label": f"Entrega prevista — #{c.get('id')} {c.get('item_nome')}",
                    "compra": c,
                    "atrasada": False,
                }
            )
    tarefas.sort(key=lambda t: (0 if t["atrasada"] else 1, t["quando"]))
    return tarefas



def metricas_eficiencia_compras(compras: list[dict]) -> dict:
    """
    Eficiência do ciclo de compras (boas práticas P2P):
    - ciclo médio solicitação → aprovação
    - ciclo médio aprovação → recebimento
    - ciclo total solicitação → recebimento
    - % com valor informado
    - % no prazo (previsão vs recebimento)
    """
    cic_aprov, cic_rec, cic_total, no_prazo, com_prev = [], [], [], 0, 0
    com_valor = 0
    n = len(compras) or 1
    for c in compras or []:
        if float(c.get("valor_item") or 0) > 0:
            com_valor += 1
        ds = _parse_data(c.get("data_solicitacao"))
        da = _parse_data(c.get("data_aprovacao"))
        dr = _parse_data(c.get("data_recebimento"))
        dp = _parse_data(c.get("data_previsao_entrega") or c.get("prazo_recebimento"))
        if ds and da:
            cic_aprov.append(max(0.0, (da - ds).total_seconds() / 86400.0))
        if da and dr:
            cic_rec.append(max(0.0, (dr - da).total_seconds() / 86400.0))
        if ds and dr:
            cic_total.append(max(0.0, (dr - ds).total_seconds() / 86400.0))
        if dr and dp:
            com_prev += 1
            if dr.date() <= dp.date():
                no_prazo += 1
    def _med(xs):
        return round(sum(xs) / len(xs), 1) if xs else None
    return {
        "ciclo_aprovacao_dias": _med(cic_aprov),
        "ciclo_recebimento_dias": _med(cic_rec),
        "ciclo_total_dias": _med(cic_total),
        "pct_com_valor": round(com_valor / max(len(compras), 1) * 100, 1),
        "pct_no_prazo": round(no_prazo / com_prev * 100, 1) if com_prev else None,
        "amostra_aprov": len(cic_aprov),
        "amostra_rec": len(cic_rec),
        "amostra_total": len(cic_total),
    }


def render_painel_superior(compras: list[dict]) -> None:
    """Dashboard + análise de preço no topo do perfil Compras."""
    m = metricas_compras(compras)
    st.markdown("#### 📊 Dashboard de Compras")
    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Solicitações ativas", m["abertas"])
    c2.metric("Recebidas", m["recebidas"])
    c3.metric("Entregas 7 dias", m["entregas_7d"])
    c4.metric("Atrasadas", m["atrasadas"])
    c5.metric("Gasto (c/ valor)", f"R$ {m['gasto']:,.0f}")
    c6.metric("Preço médio", f"R$ {m['media_preco']:,.2f}")

    if m["improdutivas"]:
        st.caption(f"⚠️ {m['improdutivas']} solicitação(ões) finalizada(s) como improdutiva(s).")

    # Eficiência de ciclo (P2P)
    ef = metricas_eficiencia_compras(compras)
    st.markdown("##### ⚡ Eficiência do ciclo de compras")
    e1, e2, e3, e4, e5 = st.columns(5)
    e1.metric(
        "Ciclo solicitação→aprovação",
        f"{ef['ciclo_aprovacao_dias']} d" if ef["ciclo_aprovacao_dias"] is not None else "—",
        help=f"Amostra: {ef['amostra_aprov']} compras",
    )
    e2.metric(
        "Ciclo aprovação→recebimento",
        f"{ef['ciclo_recebimento_dias']} d" if ef["ciclo_recebimento_dias"] is not None else "—",
        help=f"Amostra: {ef['amostra_rec']} compras",
    )
    e3.metric(
        "Ciclo total (P2P)",
        f"{ef['ciclo_total_dias']} d" if ef["ciclo_total_dias"] is not None else "—",
        help=f"Amostra: {ef['amostra_total']} compras",
    )
    e4.metric("% com valor informado", f"{ef['pct_com_valor']}%")
    e5.metric(
        "% entregas no prazo",
        f"{ef['pct_no_prazo']}%" if ef["pct_no_prazo"] is not None else "—",
    )

    with st.expander("📈 Análise de médias de preço / controle de preço", expanded=False):
        dfp = analise_media_precos(compras)
        if dfp.empty:
            st.info("Ainda não há itens com valor registrado para análise.")
        else:
            show = dfp.rename(
                columns={
                    "item_display": "Item",
                    "qtd": "Compras",
                    "media": "Média R$",
                    "minimo": "Mín R$",
                    "maximo": "Máx R$",
                    "ultimo": "Último R$",
                    "variacao_%": "Δ vs média %",
                }
            )
            cols = ["Item", "Compras", "Média R$", "Mín R$", "Máx R$", "Último R$", "Δ vs média %"]
            st.dataframe(
                show[cols].style.format(
                    {
                        "Média R$": "{:.2f}",
                        "Mín R$": "{:.2f}",
                        "Máx R$": "{:.2f}",
                        "Último R$": "{:.2f}",
                    }
                ),
                width="stretch",
                hide_index=True,
            )
            st.caption(
                "Itens com Δ alto no último preço merecem revisão de fornecedor "
                "(Purchase Price Variance)."
            )


def render_calendario(compras: list[dict]) -> None:
    tarefas = calendario_tarefas(compras, dias=14)
    with st.expander(
        f"📅 Calendário de tarefas / entregas ({len(tarefas)})",
        expanded=bool(tarefas and any(t["atrasada"] for t in tarefas)),
    ):
        if not tarefas:
            st.caption("Nenhuma entrega prevista ou tarefa pendente nos próximos 14 dias.")
            return
        # Notificações in-app para atrasadas
        atras = [t for t in tarefas if t["atrasada"]]
        if atras:
            try:
                from notificacoes import notificar

                for t in atras[:5]:
                    notificar(
                        "🛒 Entrega atrasada",
                        t["label"],
                        tag=f"compra-atraso-{t['compra'].get('id')}",
                    )
            except Exception:
                pass
            st.error(f"**{len(atras)} entrega(s) atrasada(s)** — priorize o acompanhamento.")
        for t in tarefas[:30]:
            icon = "🔴" if t["atrasada"] else ("📌" if t["tipo"] == "definir_previsao" else "📦")
            data_txt = t["quando"].strftime("%d/%m/%Y")
            c = t["compra"]
            forn = c.get("fornecedor_escolhido") or "—"
            st.markdown(
                f"{icon} **{data_txt}** — {t['label']} · forn: {forn} · "
                f"status: {c.get('status')}"
            )


def render_filtros_avancados(compras: list[dict]) -> list[dict]:
    """Painel de filtro por categoria, empreendimento, prioridade, departamento."""
    cats = sorted({(c.get("categoria") or "").strip() for c in compras if (c.get("categoria") or "").strip()})
    emps = sorted(
        {(c.get("empreendimento") or "").strip() for c in compras if (c.get("empreendimento") or "").strip()}
    )
    deps = sorted(
        {(c.get("departamento") or "").strip() for c in compras if (c.get("departamento") or "").strip()}
    )

    st.markdown("##### 🔎 Filtros (categoria · empreendimento · prioridade)")
    f1, f2, f3, f4 = st.columns(4)
    with f1:
        filtro_cp = st.multiselect(
            "Status",
            [
                "Pendente",
                "Em Cotação",
                "Aguardando retorno do fornecedor",
                "Aprovada",
                "Rejeitada",
                "Recebida",
            ],
            default=[
                "Pendente",
                "Em Cotação",
                "Aguardando retorno do fornecedor",
                "Aprovada",
            ],
            key="filtro_compras_status",
        )
    with f2:
        cat = st.selectbox(
            "Categoria",
            ["(todas)"] + cats + [x for x in CATEGORIAS_COMPRA if x not in cats],
            key="filtro_compras_cat",
        )
    with f3:
        emp = st.selectbox(
            "Empreendimento",
            ["(todos)"] + emps,
            key="filtro_compras_emp",
        )
    with f4:
        prio = st.selectbox(
            "Prioridade",
            ["(todas)", "Crítica", "Alta", "Média", "Baixa"],
            key="filtro_compras_prio",
        )
    f5, f6 = st.columns([2, 3])
    with f5:
        dep = st.selectbox(
            "Departamento",
            ["(todos)"] + deps,
            key="filtro_compras_dep",
        )
    with f6:
        busca_cp = st.text_input(
            "🔍 Buscar (item, OS, equipamento, motivo)",
            key="busca_compras",
            placeholder="Ex.: painel, OS 50, empreendimento…",
        )

    lista = filtrar_compras(
        compras,
        statuses=filtro_cp,
        busca=busca_cp,
        categoria=cat,
        empreendimento=emp,
        prioridade=prio,
        departamento=dep,
    )
    ordem_st = {
        "Pendente": 0,
        "Em Cotação": 1,
        "Aguardando retorno do fornecedor": 2,
        "Aprovada": 3,
        "Rejeitada": 4,
        "Recebida": 5,
    }
    # Prioridade como critério de ordenação secundário
    ordem_prio = {"Crítica": 0, "Alta": 1, "Média": 2, "Baixa": 3}
    lista = sorted(
        lista,
        key=lambda c: (
            ordem_st.get(str(c.get("status") or "Pendente"), 9),
            ordem_prio.get(str(c.get("prioridade") or "Média"), 5),
            -(int(c.get("id") or 0) if str(c.get("id") or "").isdigit() else 0),
        ),
    )
    return lista


def campos_extras_compra_ui(cp: dict, cid) -> dict:
    """Campos de gestão (pagamento, previsão, categoria) no detalhe da compra."""
    st.markdown("**Gestão da solicitação**")
    a, b = st.columns(2)
    with a:
        categoria = st.selectbox(
            "Categoria",
            CATEGORIAS_COMPRA,
            index=CATEGORIAS_COMPRA.index(cp["categoria"])
            if cp.get("categoria") in CATEGORIAS_COMPRA
            else len(CATEGORIAS_COMPRA) - 1,
            key=f"cp_cat_{cid}",
        )
        departamento = st.text_input(
            "Departamento",
            value=cp.get("departamento") or "",
            key=f"cp_dep_{cid}",
        )
        empreendimento = st.text_input(
            "Empreendimento",
            value=cp.get("empreendimento") or "",
            key=f"cp_emp_{cid}",
        )
        motivo = st.text_input(
            "Motivo da solicitação",
            value=cp.get("motivo") or cp.get("observacao") or "",
            key=f"cp_mot_{cid}",
        )
    with b:
        forma = st.selectbox(
            "Forma de pagamento (mín. 30 DDL recomendado)",
            FORMAS_PAGAMENTO,
            index=FORMAS_PAGAMENTO.index(cp["forma_pagamento"])
            if cp.get("forma_pagamento") in FORMAS_PAGAMENTO
            else 0,
            key=f"cp_fp_{cid}",
        )
        prazo_pag = st.number_input(
            "Prazo pagamento (dias)",
            min_value=0,
            max_value=180,
            value=int(cp.get("prazo_pagamento_dias") or 30),
            key=f"cp_pp_{cid}",
            help="Política sugerida: mínimo 30 dias (DDL).",
        )
        if prazo_pag < 30 and "PIX" not in forma and "à vista" not in forma.lower():
            st.caption("⚠️ Abaixo de 30 DDL — confirme se há autorização.")
        prev = st.text_input(
            "Previsão de entrega (AAAA-MM-DD)",
            value=(cp.get("data_previsao_entrega") or cp.get("prazo_recebimento") or "")[:10],
            key=f"cp_prev_{cid}",
        )
        forn = st.text_input(
            "Comprou de (fornecedor escolhido)",
            value=cp.get("fornecedor_escolhido") or "",
            key=f"cp_forn_{cid}",
        )
        improd = st.checkbox(
            "Finalizado improdutivo (sem valor / cancelado internamente)",
            value=bool(int(cp.get("finalizado_improdutivo") or 0)),
            key=f"cp_imp_{cid}",
        )
    return {
        "categoria": categoria,
        "departamento": departamento,
        "empreendimento": empreendimento,
        "motivo": motivo,
        "forma_pagamento": forma,
        "prazo_pagamento_dias": int(prazo_pag),
        "data_previsao_entrega": prev.strip() or None,
        "fornecedor_escolhido": forn.strip(),
        "finalizado_improdutivo": 1 if improd else 0,
    }


def linha_lista_resumo(cp: dict) -> str:
    """Linha para visão em lista: data solicitação + previsão."""
    ds = _parse_data(cp.get("data_solicitacao"))
    dp = _parse_data(cp.get("data_previsao_entrega") or cp.get("prazo_recebimento"))
    ds_t = ds.strftime("%d/%m/%Y") if ds else "—"
    dp_t = dp.strftime("%d/%m/%Y") if dp else "sem previsão"
    cat = cp.get("categoria") or "—"
    emp = cp.get("empreendimento") or "—"
    return f"📅 Sol: {ds_t} · Prev: {dp_t} · Cat: {cat} · Emp: {emp}"
