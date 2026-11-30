"""
Módulo de Gestão de Frota (carros e caminhões).

Boas práticas aplicadas (pesquisa 2025-2026):
- Preventiva por quilometragem OU tempo (o que vier primeiro)
- Níveis de serviço PM-A / PM-B / PM-C
- Checklist diário (pré-viagem) + checklist de preventiva
- Condutor responsável por veículo
- Registro de peças, custos, km no momento do serviço
- Validação de consumo de combustível (km/l) com alerta de desvio
- KPIs: custo/km, consumo médio, conformidade PM, histórico
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any

import pandas as pd
import streamlit as st

# ---------------------------------------------------------------------------
# Constantes de negócio (intervalos padrão — ajustáveis por veículo)
# ---------------------------------------------------------------------------

TIPOS_VEICULO = ["Carro", "Caminhão", "Utilitário", "Van", "Ônibus", "Outro"]

COMBUSTIVEIS = ["Gasolina", "Etanol", "Flex", "Diesel", "GNV", "Elétrico", "Híbrido"]

# Intervalos padrão (km / meses) — referência de mercado
PM_INTERVALOS = {
    "PM-A": {
        "label": "PM-A — Serviço leve (óleo/filtros)",
        "km": 10000,
        "meses": 6,
        "descricao": "Óleo + filtro, níveis, pneus, luzes, freios visual",
    },
    "PM-B": {
        "label": "PM-B — Intermediário",
        "km": 20000,
        "meses": 12,
        "descricao": "PM-A + filtros ar/combustível, freios medição, bateria, correias",
    },
    "PM-C": {
        "label": "PM-C — Completo",
        "km": 40000,
        "meses": 24,
        "descricao": "PM-B + transmissão, diferencial, arrefecimento, revisão geral",
    },
}

# Checklist veículo (modelo operacional tipo formulário de frota)
# Base: formulário CHECK-LIST VEÍCULO (níveis, segurança, iluminação, lataria)
CHECKLIST_VEICULO_PREVENTIVA = [
    ("NÍVEL DE ÓLEO DO MOTOR OK?", True),
    ("NÍVEL DE ÁGUA DO RADIADOR OK?", True),
    ("FLUIDO DE FREIO OK?", True),
    ("FLUIDO DE DIREÇÃO OK?", True),
    ("ÁGUA DO LIMPADOR OK?", True),
    ("FREIO DE ESTACIONAMENTO FUNCIONANDO?", True),
    ("EXTINTOR PRESENTE E DENTRO DA VALIDADE?", True),
    ("TRIÂNGULO PRESENTE?", True),
    ("MACACO PRESENTE?", True),
    ("CHAVE DE RODA PRESENTE?", True),
    ("DOCUMENTO DO VEÍCULO NO VEÍCULO?", True),
    ("ESTEPE EM CONDIÇÕES DE USO?", True),
    ("CALOTAS / RODAS OK?", True),
    ("TAPETES PRESENTES?", True),
    ("FARÓIS E LANTERNAS FUNCIONANDO?", True),
    ("SETAS FUNCIONANDO?", True),
    ("LUZ DE FREIO FUNCIONANDO?", True),
    ("LIMPADORES / PALHETAS OK?", True),
    ("BUZINA FUNCIONANDO?", True),
    ("PAINEL / INSTRUMENTOS OK?", True),
    ("CINTOS DE SEGURANÇA OK?", True),
    ("RETROVISORES OK?", True),
    ("PARA-BRISA SEM TRINCA CRÍTICA?", True),
    ("PNEUS (PRESSÃO E ESTADO) OK?", True),
    ("SEM VAZAMENTOS VISÍVEIS?", True),
    ("LATARIA SEM AVARIAS NOVAS?", True),
    ("ALINHAMENTO / BALANCEAMENTO EM DIA?", True),
    ("FILTROS CONFORME INTERVALO DE PM?", True),
]

# Checklist pré-viagem / checklist diário (mesma base, foco motorista)
CHECKLIST_PRE_VIAGEM = [
    ("Nível de óleo do motor", True),
    ("Nível de água do radiador", True),
    ("Fluido de freio", True),
    ("Fluido de direção", True),
    ("Água do limpador", True),
    ("Freio de estacionamento", True),
    ("Extintor", True),
    ("Triângulo", True),
    ("Macaco", True),
    ("Chave de roda", True),
    ("Documento do veículo", True),
    ("Estepe", True),
    ("Faróis / lanternas", True),
    ("Setas", True),
    ("Luz de freio", True),
    ("Limpadores", True),
    ("Buzina", True),
    ("Painel / instrumentos", True),
    ("Cintos de segurança", True),
    ("Retrovisores", True),
    ("Para-brisa", True),
    ("Pneus (pressão e estado)", True),
    ("Sem vazamentos visíveis", True),
    ("Lataria — sem avarias novas", True),
]

# Pontos de lataria (diagrama do formulário — marcar avarias)
PONTOS_LATARIA = [
    "1 — Para-choque dianteiro",
    "2 — Farol LD",
    "3 — Farol LE",
    "4 — Capô",
    "5 — Para-lama dianteiro LD",
    "6 — Para-lama dianteiro LE",
    "7 — Porta dianteira LD",
    "8 — Porta dianteira LE",
    "9 — Porta traseira LD",
    "10 — Porta traseira LE",
    "11 — Para-lama traseiro LD",
    "12 — Para-lama traseiro LE",
    "13 — Tampa traseira / porta-malas",
    "14 — Para-choque traseiro",
    "15 — Teto",
    "16 — Lateral LD",
    "17 — Lateral LE",
    "18 — Vidro traseiro",
    "19 — Retrovisor LD",
    "20 — Retrovisor LE",
]




# ---------------------------------------------------------------------------
# Camada de dados (usa conexão do database.py)
# ---------------------------------------------------------------------------


def _conn():
    from database import get_local_connection, _ensure_schema

    c = get_local_connection()
    _ensure_schema(c)
    _ensure_frota_schema(c)
    return c


def _ensure_frota_schema(conn) -> None:
    """Cria tabelas de frota se não existirem (idempotente)."""
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS veiculos (
            id INTEGER PRIMARY KEY,
            placa TEXT UNIQUE,
            tipo TEXT,
            marca TEXT,
            modelo TEXT,
            ano INTEGER,
            renavam TEXT,
            chassi TEXT,
            combustivel TEXT,
            km_atual REAL DEFAULT 0,
            km_ultima_pm REAL,
            data_ultima_pm TEXT,
            proxima_pm_km REAL,
            proxima_pm_data TEXT,
            intervalo_pm_km REAL DEFAULT 10000,
            intervalo_pm_meses INTEGER DEFAULT 6,
            nivel_pm TEXT DEFAULT 'PM-A',
            condutor_id INTEGER,
            setor TEXT,
            status TEXT DEFAULT 'Ativo',
            consumo_medio_ref REAL,
            observacao TEXT,
            data_cadastro TEXT,
            ativo INTEGER DEFAULT 1
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS condutores (
            id INTEGER PRIMARY KEY,
            nome TEXT NOT NULL,
            cnh TEXT,
            categoria_cnh TEXT,
            validade_cnh TEXT,
            telefone TEXT,
            setor TEXT,
            ativo INTEGER DEFAULT 1,
            data_cadastro TEXT
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS veiculo_manutencoes (
            id INTEGER PRIMARY KEY,
            veiculo_id INTEGER NOT NULL,
            tipo TEXT,
            nivel_pm TEXT,
            data_manutencao TEXT,
            km_no_servico REAL,
            executante TEXT,
            descricao TEXT,
            pecas_trocadas TEXT,
            custo_pecas REAL DEFAULT 0,
            custo_mao_obra REAL DEFAULT 0,
            horas_servico REAL DEFAULT 0,
            checklist_json TEXT,
            chamado_id INTEGER,
            observacao TEXT,
            oficina TEXT
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS veiculo_abastecimentos (
            id INTEGER PRIMARY KEY,
            veiculo_id INTEGER NOT NULL,
            data_abastecimento TEXT,
            km_odometro REAL,
            litros REAL,
            valor_total REAL,
            posto TEXT,
            combustivel TEXT,
            condutor_id INTEGER,
            observacao TEXT,
            km_l REAL
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS veiculo_checklist_diario (
            id INTEGER PRIMARY KEY,
            veiculo_id INTEGER NOT NULL,
            data_check TEXT,
            condutor_id INTEGER,
            km_odometro REAL,
            checklist_json TEXT,
            aprovado INTEGER DEFAULT 1,
            observacao TEXT
        )
        """
    )
    for idx_sql in (
        "CREATE INDEX IF NOT EXISTS idx_veic_placa ON veiculos(placa)",
        "CREATE INDEX IF NOT EXISTS idx_veic_status ON veiculos(status)",
        "CREATE INDEX IF NOT EXISTS idx_vman_veic ON veiculo_manutencoes(veiculo_id)",
        "CREATE INDEX IF NOT EXISTS idx_vman_data ON veiculo_manutencoes(data_manutencao)",
        "CREATE INDEX IF NOT EXISTS idx_vabast_veic ON veiculo_abastecimentos(veiculo_id)",
        "CREATE INDEX IF NOT EXISTS idx_vabast_data ON veiculo_abastecimentos(data_abastecimento)",
    ):
        try:
            cur.execute(idx_sql)
        except Exception:
            pass
    try:
        conn.commit()
    except Exception:
        pass


def _row_dict(cur, row) -> dict | None:
    if not row:
        return None
    cols = [d[0] for d in cur.description] if cur.description else []
    return {cols[i]: row[i] for i in range(len(cols))} if cols else {}


def _next_id(table: str) -> int:
    try:
        conn = _conn()
        cur = conn.cursor()
        cur.execute(f"SELECT COALESCE(MAX(id), 0) + 1 FROM {table}")
        n = cur.fetchone()[0]
        conn.close()
        return int(n or 1)
    except Exception:
        return 1


# ---- Condutores ----


def carregar_condutores(apenas_ativos: bool = True) -> list[dict]:
    try:
        conn = _conn()
        cur = conn.cursor()
        if apenas_ativos:
            cur.execute("SELECT * FROM condutores WHERE COALESCE(ativo,1)=1 ORDER BY nome")
        else:
            cur.execute("SELECT * FROM condutores ORDER BY nome")
        rows = [_row_dict(cur, r) for r in (cur.fetchall() or [])]
        conn.close()
        return [r for r in rows if r]
    except Exception:
        return []


def salvar_condutor(reg: dict) -> bool:
    try:
        if not reg.get("id"):
            reg["id"] = _next_id("condutores")
        if not reg.get("data_cadastro"):
            reg["data_cadastro"] = datetime.now().isoformat(timespec="seconds")
        conn = _conn()
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM condutores WHERE id=?", (reg["id"],))
        existe = cur.fetchone() is not None
        vals = (
            reg.get("nome") or "",
            reg.get("cnh") or "",
            reg.get("categoria_cnh") or "",
            reg.get("validade_cnh") or "",
            reg.get("telefone") or "",
            reg.get("setor") or "",
            int(reg.get("ativo") if reg.get("ativo") is not None else 1),
            reg.get("data_cadastro"),
        )
        if existe:
            cur.execute(
                """UPDATE condutores SET nome=?, cnh=?, categoria_cnh=?, validade_cnh=?,
                   telefone=?, setor=?, ativo=?, data_cadastro=? WHERE id=?""",
                (*vals, reg["id"]),
            )
        else:
            cur.execute(
                """INSERT INTO condutores
                   (id, nome, cnh, categoria_cnh, validade_cnh, telefone, setor, ativo, data_cadastro)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (reg["id"], *vals),
            )
        conn.commit()
        conn.close()
        return True
    except Exception as e:
        try:
            from database import log_error

            log_error("salvar_condutor", e)
        except Exception:
            pass
        return False


# ---- Veículos ----


def carregar_veiculos(apenas_ativos: bool = True) -> list[dict]:
    try:
        conn = _conn()
        cur = conn.cursor()
        if apenas_ativos:
            cur.execute("SELECT * FROM veiculos WHERE COALESCE(ativo,1)=1 ORDER BY placa")
        else:
            cur.execute("SELECT * FROM veiculos ORDER BY placa")
        rows = [_row_dict(cur, r) for r in (cur.fetchall() or [])]
        conn.close()
        return [r for r in rows if r]
    except Exception:
        return []


def obter_veiculo(vid: int) -> dict | None:
    try:
        conn = _conn()
        cur = conn.cursor()
        cur.execute("SELECT * FROM veiculos WHERE id=?", (int(vid),))
        d = _row_dict(cur, cur.fetchone())
        conn.close()
        return d
    except Exception:
        return None


def _calc_proxima_pm(reg: dict) -> tuple[float | None, str | None]:
    """Calcula próxima PM por km e por data (o que vier primeiro)."""
    km = float(reg.get("km_atual") or 0)
    int_km = float(reg.get("intervalo_pm_km") or 10000)
    int_meses = int(reg.get("intervalo_pm_meses") or 6)
    km_ult = reg.get("km_ultima_pm")
    data_ult = reg.get("data_ultima_pm")

    prox_km = None
    if km_ult is not None:
        try:
            prox_km = float(km_ult) + int_km
        except (TypeError, ValueError):
            prox_km = km + int_km
    else:
        prox_km = km + int_km

    prox_data = None
    if data_ult:
        try:
            base = datetime.fromisoformat(str(data_ult)[:19])
            prox_data = (base + timedelta(days=int_meses * 30)).strftime("%Y-%m-%d")
        except Exception:
            prox_data = (datetime.now() + timedelta(days=int_meses * 30)).strftime("%Y-%m-%d")
    else:
        prox_data = (datetime.now() + timedelta(days=int_meses * 30)).strftime("%Y-%m-%d")
    return prox_km, prox_data


def salvar_veiculo(reg: dict) -> bool:
    try:
        if not reg.get("id"):
            reg["id"] = _next_id("veiculos")
        if not reg.get("data_cadastro"):
            reg["data_cadastro"] = datetime.now().isoformat(timespec="seconds")
        prox_km, prox_data = _calc_proxima_pm(reg)
        reg["proxima_pm_km"] = prox_km
        reg["proxima_pm_data"] = prox_data

        conn = _conn()
        cur = conn.cursor()
        cur.execute("SELECT 1 FROM veiculos WHERE id=?", (reg["id"],))
        existe = cur.fetchone() is not None
        vals = (
            (reg.get("placa") or "").strip().upper(),
            reg.get("tipo") or "Carro",
            reg.get("marca") or "",
            reg.get("modelo") or "",
            reg.get("ano"),
            reg.get("renavam") or "",
            reg.get("chassi") or "",
            reg.get("combustivel") or "Flex",
            float(reg.get("km_atual") or 0),
            reg.get("km_ultima_pm"),
            reg.get("data_ultima_pm"),
            reg.get("proxima_pm_km"),
            reg.get("proxima_pm_data"),
            float(reg.get("intervalo_pm_km") or 10000),
            int(reg.get("intervalo_pm_meses") or 6),
            reg.get("nivel_pm") or "PM-A",
            reg.get("condutor_id"),
            reg.get("setor") or "",
            reg.get("status") or "Ativo",
            reg.get("consumo_medio_ref"),
            reg.get("observacao") or "",
            reg.get("data_cadastro"),
            int(reg.get("ativo") if reg.get("ativo") is not None else 1),
        )
        if existe:
            cur.execute(
                """UPDATE veiculos SET
                    placa=?, tipo=?, marca=?, modelo=?, ano=?, renavam=?, chassi=?,
                    combustivel=?, km_atual=?, km_ultima_pm=?, data_ultima_pm=?,
                    proxima_pm_km=?, proxima_pm_data=?, intervalo_pm_km=?,
                    intervalo_pm_meses=?, nivel_pm=?, condutor_id=?, setor=?,
                    status=?, consumo_medio_ref=?, observacao=?, data_cadastro=?, ativo=?
                WHERE id=?""",
                (*vals, reg["id"]),
            )
        else:
            cur.execute(
                """INSERT INTO veiculos (
                    id, placa, tipo, marca, modelo, ano, renavam, chassi,
                    combustivel, km_atual, km_ultima_pm, data_ultima_pm,
                    proxima_pm_km, proxima_pm_data, intervalo_pm_km,
                    intervalo_pm_meses, nivel_pm, condutor_id, setor,
                    status, consumo_medio_ref, observacao, data_cadastro, ativo
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (reg["id"], *vals),
            )
        conn.commit()
        conn.close()
        return True
    except Exception as e:
        try:
            from database import log_error

            log_error("salvar_veiculo", e)
        except Exception:
            pass
        return False


def atualizar_km_veiculo(veiculo_id: int, km: float) -> bool:
    try:
        v = obter_veiculo(veiculo_id)
        if not v:
            return False
        v["km_atual"] = float(km)
        return salvar_veiculo(v)
    except Exception:
        return False


# ---- Manutenções de veículo ----


def carregar_manutencoes_veiculo(veiculo_id: int | None = None, limite: int = 200) -> list[dict]:
    try:
        conn = _conn()
        cur = conn.cursor()
        if veiculo_id:
            cur.execute(
                """SELECT m.*, v.placa, v.modelo
                   FROM veiculo_manutencoes m
                   LEFT JOIN veiculos v ON v.id = m.veiculo_id
                   WHERE m.veiculo_id=?
                   ORDER BY m.data_manutencao DESC, m.id DESC LIMIT ?""",
                (int(veiculo_id), limite),
            )
        else:
            cur.execute(
                """SELECT m.*, v.placa, v.modelo
                   FROM veiculo_manutencoes m
                   LEFT JOIN veiculos v ON v.id = m.veiculo_id
                   ORDER BY m.data_manutencao DESC, m.id DESC LIMIT ?""",
                (limite,),
            )
        rows = [_row_dict(cur, r) for r in (cur.fetchall() or [])]
        conn.close()
        return [r for r in rows if r]
    except Exception:
        return []


def salvar_manutencao_veiculo(reg: dict, atualizar_pm: bool = True) -> bool:
    """Registra manutenção e, se preventiva, atualiza contadores do veículo."""
    try:
        if not reg.get("id"):
            reg["id"] = _next_id("veiculo_manutencoes")
        if not reg.get("data_manutencao"):
            reg["data_manutencao"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        conn = _conn()
        cur = conn.cursor()
        cur.execute(
            """INSERT OR REPLACE INTO veiculo_manutencoes (
                id, veiculo_id, tipo, nivel_pm, data_manutencao, km_no_servico,
                executante, descricao, pecas_trocadas, custo_pecas, custo_mao_obra,
                horas_servico, checklist_json, chamado_id, observacao, oficina
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                reg["id"],
                int(reg["veiculo_id"]),
                reg.get("tipo") or "Corretiva",
                reg.get("nivel_pm") or "",
                reg.get("data_manutencao"),
                reg.get("km_no_servico"),
                reg.get("executante") or "",
                reg.get("descricao") or "",
                reg.get("pecas_trocadas") or "",
                float(reg.get("custo_pecas") or 0),
                float(reg.get("custo_mao_obra") or 0),
                float(reg.get("horas_servico") or 0),
                reg.get("checklist_json") or "",
                reg.get("chamado_id"),
                reg.get("observacao") or "",
                reg.get("oficina") or "",
            ),
        )
        conn.commit()
        conn.close()

        if atualizar_pm and str(reg.get("tipo") or "").lower() in (
            "preventiva",
            "pm-a",
            "pm-b",
            "pm-c",
        ):
            v = obter_veiculo(int(reg["veiculo_id"]))
            if v:
                km = reg.get("km_no_servico")
                if km is not None:
                    v["km_atual"] = float(km)
                    v["km_ultima_pm"] = float(km)
                v["data_ultima_pm"] = str(reg.get("data_manutencao") or "")[:10]
                if reg.get("nivel_pm"):
                    v["nivel_pm"] = reg["nivel_pm"]
                    info = PM_INTERVALOS.get(reg["nivel_pm"], {})
                    if info.get("km"):
                        v["intervalo_pm_km"] = info["km"]
                    if info.get("meses"):
                        v["intervalo_pm_meses"] = info["meses"]
                salvar_veiculo(v)
        elif reg.get("km_no_servico") is not None:
            atualizar_km_veiculo(int(reg["veiculo_id"]), float(reg["km_no_servico"]))
        return True
    except Exception as e:
        try:
            from database import log_error

            log_error("salvar_manutencao_veiculo", e)
        except Exception:
            pass
        return False


# ---- Combustível ----


def registrar_abastecimento(reg: dict) -> dict | None:
    """
    Registra abastecimento e calcula km/l desde o último.
    Retorna o registro com km_l e alerta se desvio > 20% da referência.
    """
    try:
        if not reg.get("id"):
            reg["id"] = _next_id("veiculo_abastecimentos")
        if not reg.get("data_abastecimento"):
            reg["data_abastecimento"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        vid = int(reg["veiculo_id"])
        km_atual = float(reg.get("km_odometro") or 0)
        litros = float(reg.get("litros") or 0)

        # Último abastecimento para calcular trecho
        conn = _conn()
        cur = conn.cursor()
        cur.execute(
            """SELECT km_odometro, litros FROM veiculo_abastecimentos
               WHERE veiculo_id=? AND km_odometro < ?
               ORDER BY km_odometro DESC LIMIT 1""",
            (vid, km_atual),
        )
        prev = cur.fetchone()
        km_l = None
        if prev and litros > 0:
            km_ant = float(prev[0] or 0)
            delta_km = km_atual - km_ant
            if delta_km > 0:
                km_l = round(delta_km / litros, 2)
        reg["km_l"] = km_l

        cur.execute(
            """INSERT OR REPLACE INTO veiculo_abastecimentos (
                id, veiculo_id, data_abastecimento, km_odometro, litros,
                valor_total, posto, combustivel, condutor_id, observacao, km_l
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                reg["id"],
                vid,
                reg["data_abastecimento"],
                km_atual,
                litros,
                float(reg.get("valor_total") or 0),
                reg.get("posto") or "",
                reg.get("combustivel") or "",
                reg.get("condutor_id"),
                reg.get("observacao") or "",
                km_l,
            ),
        )
        conn.commit()
        conn.close()

        # Atualiza odômetro do veículo
        atualizar_km_veiculo(vid, km_atual)

        # Validação vs referência
        v = obter_veiculo(vid)
        alerta = None
        if v and km_l and v.get("consumo_medio_ref"):
            ref = float(v["consumo_medio_ref"])
            if ref > 0 and km_l < ref * 0.80:
                alerta = (
                    f"Consumo {km_l:.1f} km/l está {((ref - km_l) / ref * 100):.0f}% "
                    f"abaixo da referência ({ref:.1f} km/l). Verificar manutenção ou condução."
                )
        reg["alerta_consumo"] = alerta
        return reg
    except Exception as e:
        try:
            from database import log_error

            log_error("registrar_abastecimento", e)
        except Exception:
            pass
        return None


def carregar_abastecimentos(veiculo_id: int | None = None, limite: int = 100) -> list[dict]:
    try:
        conn = _conn()
        cur = conn.cursor()
        if veiculo_id:
            cur.execute(
                """SELECT a.*, v.placa FROM veiculo_abastecimentos a
                   LEFT JOIN veiculos v ON v.id = a.veiculo_id
                   WHERE a.veiculo_id=? ORDER BY a.data_abastecimento DESC LIMIT ?""",
                (int(veiculo_id), limite),
            )
        else:
            cur.execute(
                """SELECT a.*, v.placa FROM veiculo_abastecimentos a
                   LEFT JOIN veiculos v ON v.id = a.veiculo_id
                   ORDER BY a.data_abastecimento DESC LIMIT ?""",
                (limite,),
            )
        rows = [_row_dict(cur, r) for r in (cur.fetchall() or [])]
        conn.close()
        return [r for r in rows if r]
    except Exception:
        return []


# ---- Checklist diário ----


def salvar_checklist_diario(reg: dict) -> bool:
    try:
        if not reg.get("id"):
            reg["id"] = _next_id("veiculo_checklist_diario")
        if not reg.get("data_check"):
            reg["data_check"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn = _conn()
        cur = conn.cursor()
        cur.execute(
            """INSERT OR REPLACE INTO veiculo_checklist_diario (
                id, veiculo_id, data_check, condutor_id, km_odometro,
                checklist_json, aprovado, observacao
            ) VALUES (?,?,?,?,?,?,?,?)""",
            (
                reg["id"],
                int(reg["veiculo_id"]),
                reg["data_check"],
                reg.get("condutor_id"),
                reg.get("km_odometro"),
                reg.get("checklist_json") or "",
                int(reg.get("aprovado") if reg.get("aprovado") is not None else 1),
                reg.get("observacao") or "",
            ),
        )
        conn.commit()
        conn.close()
        if reg.get("km_odometro") is not None:
            atualizar_km_veiculo(int(reg["veiculo_id"]), float(reg["km_odometro"]))
        return True
    except Exception:
        return False


# ---- Relatórios / KPIs ----


def resumo_frota() -> dict:
    veics = carregar_veiculos(apenas_ativos=True)
    hoje = datetime.now().date()
    vencidas = 0
    proximas = 0
    for v in veics:
        # por data
        pd_ = v.get("proxima_pm_data")
        if pd_:
            try:
                d = datetime.fromisoformat(str(pd_)[:10]).date()
                dias = (d - hoje).days
                if dias < 0:
                    vencidas += 1
                elif dias <= 15:
                    proximas += 1
            except Exception:
                pass
        # por km
        prox_km = v.get("proxima_pm_km")
        km = float(v.get("km_atual") or 0)
        if prox_km is not None:
            try:
                if km >= float(prox_km):
                    vencidas += 1
                elif float(prox_km) - km <= 1000:
                    proximas += 1
            except Exception:
                pass
    mans = carregar_manutencoes_veiculo(limite=500)
    custo_total = sum(
        float(m.get("custo_pecas") or 0) + float(m.get("custo_mao_obra") or 0) for m in mans
    )
    return {
        "total_veiculos": len(veics),
        "pm_vencidas": vencidas,
        "pm_proximas": proximas,
        "custo_manutencao": round(custo_total, 2),
        "condutores": len(carregar_condutores()),
    }


def relatorio_custo_por_veiculo(dias: int = 90) -> pd.DataFrame:
    corte = datetime.now() - timedelta(days=dias)
    mans = carregar_manutencoes_veiculo(limite=2000)
    rows = []
    for m in mans:
        try:
            dt = datetime.fromisoformat(str(m.get("data_manutencao") or "")[:19])
            if dt < corte:
                continue
        except Exception:
            continue
        placa = m.get("placa") or f"ID {m.get('veiculo_id')}"
        custo = float(m.get("custo_pecas") or 0) + float(m.get("custo_mao_obra") or 0)
        rows.append(
            {
                "Placa": placa,
                "Modelo": m.get("modelo") or "",
                "Tipo": m.get("tipo"),
                "Data": m.get("data_manutencao"),
                "Km": m.get("km_no_servico"),
                "Peças": m.get("pecas_trocadas"),
                "Custo peças": float(m.get("custo_pecas") or 0),
                "Mão de obra": float(m.get("custo_mao_obra") or 0),
                "Total": custo,
            }
        )
    return pd.DataFrame(rows)


def relatorio_consumo(dias: int = 90) -> pd.DataFrame:
    abasts = carregar_abastecimentos(limite=500)
    corte = datetime.now() - timedelta(days=dias)
    rows = []
    for a in abasts:
        try:
            dt = datetime.fromisoformat(str(a.get("data_abastecimento") or "")[:19])
            if dt < corte:
                continue
        except Exception:
            continue
        rows.append(
            {
                "Placa": a.get("placa") or "",
                "Data": a.get("data_abastecimento"),
                "Km": a.get("km_odometro"),
                "Litros": a.get("litros"),
                "Valor R$": a.get("valor_total"),
                "km/l": a.get("km_l"),
                "Posto": a.get("posto"),
            }
        )
    return pd.DataFrame(rows)


def veiculos_pm_alerta() -> list[dict]:
    """Lista veículos com PM vencida ou próxima (km ou data)."""
    veics = carregar_veiculos(apenas_ativos=True)
    hoje = datetime.now().date()
    out = []
    for v in veics:
        motivo = []
        prioridade = 2
        pd_ = v.get("proxima_pm_data")
        if pd_:
            try:
                d = datetime.fromisoformat(str(pd_)[:10]).date()
                dias = (d - hoje).days
                if dias < 0:
                    motivo.append(f"data vencida há {abs(dias)} d")
                    prioridade = 0
                elif dias <= 15:
                    motivo.append(f"vence em {dias} d")
                    prioridade = min(prioridade, 1)
            except Exception:
                pass
        prox_km = v.get("proxima_pm_km")
        km = float(v.get("km_atual") or 0)
        if prox_km is not None:
            try:
                resto = float(prox_km) - km
                if resto <= 0:
                    motivo.append(f"km vencido ({km:.0f}/{float(prox_km):.0f})")
                    prioridade = 0
                elif resto <= 1000:
                    motivo.append(f"faltam {resto:.0f} km")
                    prioridade = min(prioridade, 1)
            except Exception:
                pass
        if motivo:
            out.append(
                {
                    **v,
                    "motivo_alerta": " · ".join(motivo),
                    "prioridade_alerta": prioridade,
                }
            )
    out.sort(key=lambda x: (x.get("prioridade_alerta", 9), x.get("placa") or ""))
    return out


def montar_checklist_json(itens: list[dict]) -> str:
    d = {}
    for it in itens:
        t = it.get("texto") or ""
        if t:
            d[t] = {"sim": bool(it.get("sim", True)), "obs": str(it.get("obs") or "")}
    return json.dumps(d, ensure_ascii=False)


# ---------------------------------------------------------------------------
# UI Streamlit — aba Frota
# ---------------------------------------------------------------------------


def render_aba_frota(setores: list | None = None, equipe_df=None):
    """Renderiza a seção completa de Frota dentro do app."""
    setores = setores or []
    header = st.container()
    with header:
        st.markdown("### 🚗 Frota — Carros e Caminhões")
        st.caption(
            "Preventiva por **km ou tempo** (o que vier primeiro) · Checklist · "
            "Condutores · Combustível · Custos e peças"
        )

    res = resumo_frota()
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Veículos", res["total_veiculos"])
    c2.metric("PM vencidas", res["pm_vencidas"])
    c3.metric("PM próximas", res["pm_proximas"])
    c4.metric("Condutores", res["condutores"])
    c5.metric("Custo manut. (reg.)", f"R$ {res['custo_manutencao']:,.2f}")

    # Alertas PM
    alertas = veiculos_pm_alerta()
    if alertas:
        with st.expander(f"⚠️ {len(alertas)} veículo(s) com preventiva a vencer/vencida", expanded=True):
            for a in alertas[:15]:
                cor = "🔴" if a.get("prioridade_alerta") == 0 else "🟡"
                st.markdown(
                    f"{cor} **{a.get('placa')}** — {a.get('modelo') or ''} · "
                    f"{a.get('motivo_alerta')} · km atual {float(a.get('km_atual') or 0):.0f}"
                )

    tab_cad, tab_os, tab_man, tab_comb, tab_check, tab_cond, tab_rel = st.tabs(
        [
            "🚙 Cadastro",
            "🎫 OS / Chamado",
            "🔧 Manutenções",
            "⛽ Combustível",
            "📋 Checklist diário",
            "👤 Condutores",
            "📊 Relatórios",
        ]
    )

    # ---- Cadastro de veículos ----
    with tab_cad:
        modo = st.radio("Modo", ["Novo", "Editar"], horizontal=True, key="frota_modo_veic")
        base: dict = {}
        if modo == "Editar":
            todos = carregar_veiculos(apenas_ativos=False)
            if not todos:
                st.info("Nenhum veículo cadastrado.")
            else:
                labels = {
                    f"{v.get('placa')} · {v.get('modelo') or ''} (km {float(v.get('km_atual') or 0):.0f})": v
                    for v in todos
                }
                esc = st.selectbox("Veículo", list(labels.keys()), key="frota_edit_sel")
                base = labels.get(esc) or {}

        with st.form("form_veiculo_frota"):
            c1, c2, c3 = st.columns(3)
            with c1:
                placa = st.text_input("Placa *", value=base.get("placa") or "")
                tipo = st.selectbox(
                    "Tipo",
                    TIPOS_VEICULO,
                    index=TIPOS_VEICULO.index(base["tipo"])
                    if base.get("tipo") in TIPOS_VEICULO
                    else 0,
                )
                marca = st.text_input("Marca", value=base.get("marca") or "")
                modelo = st.text_input("Modelo", value=base.get("modelo") or "")
            with c2:
                ano = st.number_input(
                    "Ano", min_value=1980, max_value=2035, value=int(base.get("ano") or 2020)
                )
                combustivel = st.selectbox(
                    "Combustível",
                    COMBUSTIVEIS,
                    index=COMBUSTIVEIS.index(base["combustivel"])
                    if base.get("combustivel") in COMBUSTIVEIS
                    else 2,
                )
                km_atual = st.number_input(
                    "Km atual", min_value=0.0, value=float(base.get("km_atual") or 0), step=100.0
                )
                consumo_ref = st.number_input(
                    "Consumo ref. (km/l)",
                    min_value=0.0,
                    value=float(base.get("consumo_medio_ref") or 0),
                    step=0.1,
                    help="Usado para alertar desvio > 20% no abastecimento",
                )
            with c3:
                int_km = st.number_input(
                    "Intervalo PM (km)",
                    min_value=1000.0,
                    value=float(base.get("intervalo_pm_km") or 10000),
                    step=1000.0,
                )
                int_meses = st.number_input(
                    "Intervalo PM (meses)",
                    min_value=1,
                    value=int(base.get("intervalo_pm_meses") or 6),
                )
                nivel = st.selectbox(
                    "Nível PM padrão",
                    list(PM_INTERVALOS.keys()),
                    index=list(PM_INTERVALOS.keys()).index(base["nivel_pm"])
                    if base.get("nivel_pm") in PM_INTERVALOS
                    else 0,
                )
                status = st.selectbox(
                    "Status",
                    ["Ativo", "Em manutenção", "Inativo"],
                    index=["Ativo", "Em manutenção", "Inativo"].index(base["status"])
                    if base.get("status") in ("Ativo", "Em manutenção", "Inativo")
                    else 0,
                )
            setor_v = st.selectbox(
                "Setor",
                [""] + list(setores),
                index=([""] + list(setores)).index(base.get("setor"))
                if base.get("setor") in ([""] + list(setores))
                else 0,
            )
            conds = carregar_condutores()
            cond_opts = {f"{c.get('nome')} (#{c.get('id')})": c.get("id") for c in conds}
            cond_opts["(nenhum)"] = None
            cond_sel = st.selectbox(
                "Condutor responsável",
                list(cond_opts.keys()),
                key="frota_cond_veic",
            )
            obs = st.text_area("Observação", value=base.get("observacao") or "", height=60)
            ok = st.form_submit_button("💾 Salvar veículo", type="primary")
        if ok:
            if not (placa or "").strip():
                st.error("Placa obrigatória.")
            else:
                reg = {
                    "id": base.get("id"),
                    "placa": placa.strip().upper(),
                    "tipo": tipo,
                    "marca": marca,
                    "modelo": modelo,
                    "ano": int(ano),
                    "combustivel": combustivel,
                    "km_atual": float(km_atual),
                    "intervalo_pm_km": float(int_km),
                    "intervalo_pm_meses": int(int_meses),
                    "nivel_pm": nivel,
                    "status": status,
                    "setor": setor_v or "",
                    "condutor_id": cond_opts.get(cond_sel),
                    "consumo_medio_ref": float(consumo_ref) if consumo_ref else None,
                    "observacao": obs,
                    "km_ultima_pm": base.get("km_ultima_pm"),
                    "data_ultima_pm": base.get("data_ultima_pm"),
                    "ativo": 1 if status != "Inativo" else 0,
                }
                if salvar_veiculo(reg):
                    st.success(f"Veículo **{reg['placa']}** salvo.")
                    st.rerun()
                else:
                    st.error("Falha ao salvar (placa duplicada?).")

        st.divider()
        st.markdown("#### Frota cadastrada")
        dfv = pd.DataFrame(carregar_veiculos(apenas_ativos=False))
        if dfv.empty:
            st.info("Nenhum veículo.")
        else:
            cols_show = [
                c
                for c in [
                    "id",
                    "placa",
                    "tipo",
                    "marca",
                    "modelo",
                    "ano",
                    "km_atual",
                    "proxima_pm_km",
                    "proxima_pm_data",
                    "status",
                    "setor",
                ]
                if c in dfv.columns
            ]
            st.dataframe(dfv[cols_show], width="stretch", hide_index=True)

    # ---- Abrir OS vinculada a veículo ----
    with tab_os:
        st.markdown("#### OS / Chamados da frota")
        st.caption(
            "Abre OS no fluxo normal de chamados (fila da Equipe de Manutenção). "
            "O equipamento fica como **VEÍCULO PLACA**. Ao concluir, registre a manutenção na aba Manutenções."
        )

        # ---- OS abertas vinculadas a veículos ----
        try:
            chamados_sess = list(st.session_state.get("chamados") or [])
            if not chamados_sess:
                from database import carregar_dados
                chamados_sess = carregar_dados() or []
                st.session_state.chamados = chamados_sess
        except Exception:
            chamados_sess = list(st.session_state.get("chamados") or [])

        def _eh_veiculo(c):
            eq = str(c.get("equipamento") or "")
            return eq.upper().startswith("VEÍCULO") or eq.upper().startswith("VEICULO")

        abertos = [
            c
            for c in chamados_sess
            if _eh_veiculo(c)
            and str(c.get("status") or "").lower()
            not in ("concluído", "concluido", "cancelado", "cancelada")
        ]
        if abertos:
            st.markdown(f"**{len(abertos)} OS aberta(s) de veículo**")
            for c in sorted(abertos, key=lambda x: int(x.get("id") or 0), reverse=True)[:20]:
                st.markdown(
                    f"- **#{c.get('id')}** · {c.get('status')} · {c.get('prioridade')} · "
                    f"{c.get('equipamento')} — {(c.get('descricao') or '')[:80]}"
                )
        else:
            st.info("Nenhuma OS de veículo em aberto no momento.")

        st.divider()
        st.markdown("##### Abrir nova OS para veículo")
        veics = carregar_veiculos(apenas_ativos=True)
        if not veics:
            st.warning("Cadastre veículos primeiro (aba Cadastro).")
        else:
            vmap = {
                f"{v.get('placa')} · {v.get('modelo') or v.get('tipo')}": v for v in veics
            }
            with st.form("form_os_veiculo"):
                vsel = st.selectbox("Veículo *", list(vmap.keys()))
                prioridade = st.selectbox(
                    "Prioridade", ["Crítica", "Alta", "Média", "Baixa"], index=2
                )
                tipo_os = st.selectbox(
                    "Tipo",
                    [
                        "Corretiva",
                        "Preventiva PM-A",
                        "Preventiva PM-B",
                        "Preventiva PM-C",
                        "Revisão",
                    ],
                )
                km_os = st.number_input("Km atual (odômetro)", min_value=0.0, step=100.0)
                desc = st.text_area("Descrição do problema / serviço *", height=100)
                solicitante = st.text_input("Solicitante", value="Frota / Condutor")
                contato = st.text_input("WhatsApp (opcional)", placeholder="11999999999")
                enviar = st.form_submit_button("🚀 Abrir OS", type="primary")
            if enviar:
                if not desc.strip():
                    st.error("Descreva o serviço.")
                else:
                    v = vmap[vsel]
                    if km_os > 0:
                        atualizar_km_veiculo(int(v["id"]), float(km_os))
                    try:
                        from database import proximo_id_chamado, salvar_chamado

                        novo_id = proximo_id_chamado()
                        novo = {
                            "id": novo_id,
                            "solicitante": solicitante.strip() or "Frota",
                            "contato_solicitante": (contato or "").strip(),
                            "data_hora_abertura": datetime.now().isoformat(),
                            "setor": v.get("setor") or "Frota",
                            "equipamento": f"VEÍCULO {v.get('placa')} — {v.get('modelo') or ''}",
                            "prioridade": prioridade,
                            "descricao": f"[{tipo_os}] {desc.strip()} | Km: {km_os or v.get('km_atual')}",
                            "status": "Aberto",
                            "executante": "",
                            "data_hora_inicio": None,
                            "data_hora_conclusao": None,
                            "foto_path": None,
                            "solucao_descricao": "",
                            "foto_solucao_path": None,
                            "comentario_conclusao": "",
                            "peca_solicitada": "",
                            "peca_observacao": "",
                            "data_solicitacao_peca": None,
                        }
                        if salvar_chamado(novo):
                            st.session_state.setdefault("chamados", []).append(novo)
                            st.success(
                                f"OS **#{novo_id}** aberta para {v.get('placa')}. "
                                "Aparece na **Fila de OS** da Equipe de Manutenção."
                            )
                            try:
                                from notificacoes import notificar

                                notificar(
                                    f"🚗 OS Frota #{novo_id}",
                                    f"{prioridade} · {v.get('placa')} · {tipo_os}",
                                    tag=f"frota-{novo_id}",
                                )
                            except Exception:
                                pass
                            st.rerun()
                        else:
                            st.error("Falha ao salvar chamado.")
                    except Exception as e:
                        st.error(f"Erro: {e}")

    # ---- Registrar manutenção executada ----
    with tab_man:
        st.markdown("#### Registrar manutenção executada")
        veics = carregar_veiculos(apenas_ativos=True)
        if not veics:
            st.warning("Cadastre veículos primeiro.")
        else:
            vmap = {f"{v.get('placa')} · {v.get('modelo') or ''}": v for v in veics}
            vsel = st.selectbox("Veículo", list(vmap.keys()), key="man_veic_sel")
            v = vmap[vsel]
            tipo_m = st.selectbox(
                "Tipo",
                ["Preventiva", "Corretiva", "Preditiva", "Revisão"],
                key="man_tipo",
            )
            nivel_m = ""
            if tipo_m == "Preventiva":
                nivel_m = st.selectbox("Nível PM", list(PM_INTERVALOS.keys()), key="man_nivel")
                st.caption(PM_INTERVALOS[nivel_m]["descricao"])

            with st.form("form_man_veic"):
                c1, c2 = st.columns(2)
                with c1:
                    km_s = st.number_input(
                        "Km no serviço",
                        min_value=0.0,
                        value=float(v.get("km_atual") or 0),
                        step=50.0,
                    )
                    exec_m = st.text_input("Executante / oficina")
                    horas = st.number_input("Horas de serviço", min_value=0.0, step=0.5)
                with c2:
                    custo_p = st.number_input("Custo peças (R$)", min_value=0.0, step=10.0)
                    custo_mo = st.number_input("Custo mão de obra (R$)", min_value=0.0, step=10.0)
                    oficina = st.text_input("Oficina / fornecedor")
                pecas = st.text_area(
                    "Peças / itens trocados",
                    placeholder="Óleo 5W30 4L, filtro de óleo, filtro de ar…",
                    height=70,
                )
                desc_m = st.text_area("Descrição do serviço", height=70)
                obs_m = st.text_input("Observação")
                chamado_link = st.number_input(
                    "Nº da OS / chamado (opcional)",
                    min_value=0,
                    value=0,
                    step=1,
                    help="Vincule esta manutenção a uma OS aberta na fila de chamados",
                )

                # Checklist se preventiva
                ck_itens = []
                if tipo_m == "Preventiva":
                    st.markdown("**Checklist preventiva**")
                    for idx, (texto, padrao) in enumerate(CHECKLIST_VEICULO_PREVENTIVA):
                        cols = st.columns([3, 1])
                        with cols[0]:
                            st.caption(f"{idx+1}. {texto}")
                        with cols[1]:
                            sim = st.checkbox("SIM", value=padrao, key=f"ck_v_{idx}")
                        ck_itens.append({"texto": texto, "sim": sim, "obs": ""})

                gravar = st.form_submit_button("💾 Registrar manutenção", type="primary")
            if gravar:
                ck_json = montar_checklist_json(ck_itens) if ck_itens else ""
                reg = {
                    "veiculo_id": int(v["id"]),
                    "tipo": tipo_m,
                    "nivel_pm": nivel_m,
                    "km_no_servico": float(km_s),
                    "executante": exec_m,
                    "descricao": desc_m,
                    "pecas_trocadas": pecas,
                    "custo_pecas": float(custo_p),
                    "custo_mao_obra": float(custo_mo),
                    "horas_servico": float(horas),
                    "checklist_json": ck_json,
                    "observacao": obs_m,
                    "oficina": oficina,
                    "chamado_id": int(chamado_link) if chamado_link else None,
                }
                if salvar_manutencao_veiculo(reg, atualizar_pm=(tipo_m == "Preventiva")):
                    st.success("Manutenção registrada. Contadores de PM atualizados." if tipo_m == "Preventiva" else "Manutenção registrada.")
                    st.rerun()
                else:
                    st.error("Falha ao salvar.")

        st.divider()
        st.markdown("#### Histórico recente")
        hist = carregar_manutencoes_veiculo(limite=50)
        if hist:
            dfh = pd.DataFrame(hist)
            cols = [
                c
                for c in [
                    "data_manutencao",
                    "placa",
                    "tipo",
                    "nivel_pm",
                    "km_no_servico",
                    "pecas_trocadas",
                    "custo_pecas",
                    "custo_mao_obra",
                    "executante",
                ]
                if c in dfh.columns
            ]
            st.dataframe(dfh[cols], width="stretch", hide_index=True)
        else:
            st.caption("Sem registros ainda.")

    # ---- Combustível ----
    with tab_comb:
        st.markdown("#### Registrar abastecimento")
        st.caption(
            "Calcula **km/l** automaticamente desde o último abastecimento. "
            "Alerta se consumo ficar >20% abaixo da referência do veículo."
        )
        veics = carregar_veiculos(apenas_ativos=True)
        if not veics:
            st.warning("Cadastre veículos primeiro.")
        else:
            vmap = {f"{v.get('placa')} · ref {v.get('consumo_medio_ref') or '—'} km/l": v for v in veics}
            with st.form("form_abast"):
                vsel = st.selectbox("Veículo", list(vmap.keys()))
                c1, c2, c3 = st.columns(3)
                with c1:
                    km_a = st.number_input("Km odômetro *", min_value=0.0, step=10.0)
                    litros = st.number_input("Litros *", min_value=0.1, step=1.0)
                with c2:
                    valor = st.number_input("Valor total (R$)", min_value=0.0, step=10.0)
                    posto = st.text_input("Posto")
                with c3:
                    comb = st.selectbox("Combustível", COMBUSTIVEIS)
                    obs_a = st.text_input("Obs.")
                ok_a = st.form_submit_button("⛽ Registrar", type="primary")
            if ok_a:
                v = vmap[vsel]
                res_a = registrar_abastecimento(
                    {
                        "veiculo_id": int(v["id"]),
                        "km_odometro": float(km_a),
                        "litros": float(litros),
                        "valor_total": float(valor),
                        "posto": posto,
                        "combustivel": comb,
                        "observacao": obs_a,
                    }
                )
                if res_a:
                    if res_a.get("km_l"):
                        st.success(f"Registrado. Consumo do trecho: **{res_a['km_l']:.2f} km/l**")
                    else:
                        st.success("Registrado (primeiro abastecimento — km/l a partir do próximo).")
                    if res_a.get("alerta_consumo"):
                        st.warning(res_a["alerta_consumo"])
                    st.rerun()
                else:
                    st.error("Falha ao registrar.")

        st.divider()
        df_c = relatorio_consumo(dias=180)
        if not df_c.empty:
            st.dataframe(df_c, width="stretch", hide_index=True)
            media = df_c["km/l"].dropna()
            if len(media):
                st.metric("Consumo médio (período)", f"{media.mean():.2f} km/l")
        else:
            st.caption("Sem abastecimentos.")

    # ---- Checklist diário ----
    with tab_check:
        st.markdown("#### Checklist pré-viagem (motorista)")
        veics = carregar_veiculos(apenas_ativos=True)
        if not veics:
            st.warning("Cadastre veículos primeiro.")
        else:
            vmap = {f"{v.get('placa')}": v for v in veics}
            vsel = st.selectbox("Veículo", list(vmap.keys()), key="chk_veic")
            v = vmap[vsel]
            conds = carregar_condutores()
            cond_map = {c.get("nome"): c.get("id") for c in conds}
            cond_nome = st.selectbox(
                "Condutor", list(cond_map.keys()) if cond_map else ["—"], key="chk_cond"
            )
            km_c = st.number_input(
                "Km odômetro",
                min_value=0.0,
                value=float(v.get("km_atual") or 0),
                key="chk_km",
            )
            ck_itens = []
            st.markdown("##### Itens do veículo (marque quando **OK**)")
            cols_ck = st.columns(2)
            for idx, (texto, padrao) in enumerate(CHECKLIST_PRE_VIAGEM):
                with cols_ck[idx % 2]:
                    sim = st.checkbox(texto, value=padrao, key=f"pre_{idx}")
                ck_itens.append({"texto": texto, "sim": sim, "obs": ""})
            st.markdown("##### Lataria — marque pontos com avaria")
            st.caption("Referência do diagrama: para-choques, faróis, portas, teto, retrovisores…")
            avarias = st.multiselect(
                "Pontos com avaria / amassado / risco",
                PONTOS_LATARIA,
                key="pre_lataria",
            )
            if avarias:
                ck_itens.append(
                    {
                        "texto": "Lataria — pontos com avaria: " + "; ".join(avarias),
                        "sim": False,
                        "obs": "; ".join(avarias),
                    }
                )
            obs_c = st.text_input("Observação / defeitos encontrados")
            if st.button("✅ Salvar checklist", type="primary", key="btn_chk_diario"):
                aprovado = all(i["sim"] for i in ck_itens if "ANORMAL" not in i["texto"].upper() and "VAZAMENTO" not in i["texto"].upper() and "RUÍDO" not in i["texto"].upper() and "ALERTA" not in i["texto"].upper())
                # itens negativos: se marcados SIM = problema
                for i in ck_itens:
                    t = i["texto"].upper()
                    if any(x in t for x in ("VAZAMENTO", "RUÍDO", "ALERTA", "ANORMAL")) and i["sim"]:
                        aprovado = False
                ok = salvar_checklist_diario(
                    {
                        "veiculo_id": int(v["id"]),
                        "condutor_id": cond_map.get(cond_nome),
                        "km_odometro": float(km_c),
                        "checklist_json": montar_checklist_json(ck_itens),
                        "aprovado": 1 if aprovado else 0,
                        "observacao": obs_c,
                    }
                )
                if ok:
                    if aprovado:
                        st.success("Checklist OK — veículo liberado.")
                    else:
                        st.warning(
                            "Checklist com restrições. Abra uma OS se necessário (aba OS / Chamado)."
                        )
                    st.rerun()

    # ---- Condutores ----
    with tab_cond:
        st.markdown("#### Cadastro de condutores")
        with st.form("form_condutor"):
            c1, c2 = st.columns(2)
            with c1:
                nome_c = st.text_input("Nome *")
                cnh = st.text_input("CNH")
                cat = st.selectbox("Categoria CNH", ["B", "C", "D", "E", "AB", "AC", "AD", "AE"])
            with c2:
                val = st.date_input("Validade CNH")
                tel = st.text_input("Telefone")
                set_c = st.selectbox("Setor", [""] + list(setores), key="cond_setor")
            if st.form_submit_button("💾 Salvar condutor", type="primary"):
                if not nome_c.strip():
                    st.error("Nome obrigatório.")
                elif salvar_condutor(
                    {
                        "nome": nome_c.strip(),
                        "cnh": cnh,
                        "categoria_cnh": cat,
                        "validade_cnh": str(val),
                        "telefone": tel,
                        "setor": set_c or "",
                        "ativo": 1,
                    }
                ):
                    st.success("Condutor salvo.")
                    st.rerun()
        df_cond = pd.DataFrame(carregar_condutores(apenas_ativos=False))
        if not df_cond.empty:
            st.dataframe(df_cond, width="stretch", hide_index=True)

    # ---- Relatórios ----
    with tab_rel:
        st.markdown("#### Relatórios da frota")
        dias = st.slider("Período (dias)", 30, 365, 90, key="frota_rel_dias")
        df_custo = relatorio_custo_por_veiculo(dias=dias)
        df_cons = relatorio_consumo(dias=dias)

        r1, r2 = st.columns(2)
        with r1:
            st.markdown("**Custos de manutenção**")
            if df_custo.empty:
                st.caption("Sem dados.")
            else:
                st.dataframe(df_custo, width="stretch", hide_index=True)
                total = df_custo["Total"].sum()
                st.metric("Total período", f"R$ {total:,.2f}")
                try:
                    from exportar_excel import dataframe_para_excel, nome_arquivo_excel

                    xlsx = dataframe_para_excel(df_custo, sheet_name="Custos Frota")
                    st.download_button(
                        "📗 Excel custos",
                        data=xlsx,
                        file_name=nome_arquivo_excel("frota_custos"),
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        key="dl_frota_custo",
                    )
                except Exception:
                    pass
        with r2:
            st.markdown("**Consumo de combustível**")
            if df_cons.empty:
                st.caption("Sem dados.")
            else:
                st.dataframe(df_cons, width="stretch", hide_index=True)
                m = df_cons["km/l"].dropna()
                if len(m):
                    st.metric("Média km/l", f"{m.mean():.2f}")
                try:
                    from exportar_excel import dataframe_para_excel, nome_arquivo_excel

                    xlsx2 = dataframe_para_excel(df_cons, sheet_name="Consumo")
                    st.download_button(
                        "📗 Excel consumo",
                        data=xlsx2,
                        file_name=nome_arquivo_excel("frota_consumo"),
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                        key="dl_frota_cons",
                    )
                except Exception:
                    pass

        st.markdown("**Conformidade preventiva**")
        alertas = veiculos_pm_alerta()
        ativos = carregar_veiculos(apenas_ativos=True)
        n_ok = len(ativos) - len(alertas)
        st.write(
            f"Em dia: **{max(0, n_ok)}** · Com alerta: **{len(alertas)}** · "
            f"Conformidade aproximada: **{(n_ok / len(ativos) * 100) if ativos else 0:.0f}%**"
        )
        if alertas:
            st.dataframe(
                pd.DataFrame(
                    [
                        {
                            "Placa": a.get("placa"),
                            "Modelo": a.get("modelo"),
                            "Km": a.get("km_atual"),
                            "Próx. km": a.get("proxima_pm_km"),
                            "Próx. data": a.get("proxima_pm_data"),
                            "Motivo": a.get("motivo_alerta"),
                        }
                        for a in alertas
                    ]
                ),
                width="stretch",
                hide_index=True,
            )
