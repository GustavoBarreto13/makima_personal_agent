"""Spec 090 — o espelho Git nunca perde um arquivo do vault nem uma nota quando caminhos mudam de dono.

Primeiro, os casos que já deram problema, um a um. Depois, sequências sorteadas de criar, editar, mover e apagar nos dois
lados, com limites pequenos por ciclo, envio recusado e resposta perdida. A conferência é simples: cada trecho escrito leva
um código único, e todo código precisa continuar existindo; e, no fim, Caderno e vault precisam ter os mesmos arquivos.

Como rodar:
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/postgres"
    pytest tests/agents/test_kurisu_git_paths_db.py -v
    KURISU_FUZZ_SEEDS=1000:1200 pytest tests/agents/test_kurisu_git_paths_db.py -k sorteio     # outras sementes
"""

import os
import random
import re

import pytest

from agents.kurisu.notes import git_sync as G, tools as T
from agents.kurisu.notes.git_sync import GitError
from agents.kurisu.notes.line_endings import to_lf
from tests.agents.test_kurisu_git_sync import FakeGitHub, banco, body, conectar, edit, nota  # noqa: F401 — `banco` é fixture

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")


class Vault(FakeGitHub):
    """O repositório em memória, tão exigente quanto o GitHub: não apaga o que não existe nem aceita caminho repetido."""

    perder_resposta = False

    def commit(self, parent, base_tree, entries, message, before):
        if parent != self.head()[0]:
            raise GitError("O repositório mudou durante a sincronização; tento de novo no próximo ciclo.", 422)
        caminhos = [e["path"] for e in entries]
        assert len(caminhos) == len(set(caminhos)), caminhos
        for e in entries:
            assert "content" in e or e["sha"] or e["path"] in self.files, f"apagar {e['path']}, que não existe"
            assert "content" in e or not e["sha"] or e["sha"] in self.blobs
        sha = super().commit(parent, base_tree, entries, message, before)
        if self.perder_resposta:
            self.perder_resposta = False
            raise GitError("Não consegui falar com o GitHub agora.")
        return sha


def linhas() -> list[dict]:
    with T._cursor() as cur:   # noqa: SLF001
        cur.execute("SELECT id, path, body_md, deleted_at, git_path FROM kurisu_notes ORDER BY path, body_md")
        return cur.fetchall()


def ativas() -> dict[str, str]:
    return {r["path"]: to_lf(r["body_md"]) for r in linhas() if r["deleted_at"] is None}


def arquivos(gh) -> dict[str, str]:
    return {p: to_lf(d.decode().lstrip("\ufeff")) for p, d in gh.files.items() if p.endswith(".md")}


def invariante(gh) -> None:
    """Cada caminho do espelho tem uma nota só, e o arquivo existe no repositório."""
    donos = [r["git_path"] for r in linhas() if r["git_path"] is not None]
    assert len(donos) == len(set(donos)), f"caminho com duas notas: {sorted(donos)}"
    assert set(donos) <= set(gh.files), f"nota apontando para arquivo que não existe: {set(donos) - set(gh.files)}"


def rodar(gh) -> dict:
    r = G.run(client=gh)
    assert r["status"] == "ok", r
    invariante(gh)
    return r["stats"]


def ate_parar(gh, maximo: int = 40) -> None:
    """Sincronizar até não haver mais o que fazer; no fim, os dois lados têm os mesmos arquivos."""
    for _ in range(maximo):
        if rodar(gh).get("idle"):
            # Arquivo de nota apagada aqui e editada lá é mantido no vault de propósito.
            mantidos = {r["git_path"] for r in linhas() if r["deleted_at"] is not None}
            assert ativas() == {p: t for p, t in arquivos(gh).items() if p not in mantidos}
            return
    estado = [(r["path"], r["git_path"], bool(r["deleted_at"]), r["body_md"]) for r in linhas()]
    raise AssertionError(f"a sincronização não chega ao fim: {estado} × {gh.files}")


def mover(n: dict, titulo: str, pasta: str | None = None) -> None:
    r = T.move_note(n["id"], folder=pasta, title=titulo)
    assert r["status"] == "ok", r


def lixeira() -> list[str]:
    return [r["path"] for r in linhas() if r["deleted_at"] is not None]


# ── achado 1: o limite do ciclo e o caminho reaproveitado ────────────────────────────────────────────────────────

def test_nota_movida_e_editada_alem_do_limite_libera_o_caminho(banco, monkeypatch):  # noqa: F811
    a = nota("A", body="texto de A\n")
    gh = Vault()
    conectar(gh)
    rodar(gh)
    monkeypatch.setattr(G, "MAX_READS_PER_CYCLE", 0)
    edit(a["id"], "texto de A\neditado\n")
    mover(a, "B")
    nota("A", body="outra nota\n")
    rodar(gh)
    assert gh.text("B.md").startswith("texto de A\n") and gh.text("A.md") == "outra nota\n"
    monkeypatch.setattr(G, "MAX_READS_PER_CYCLE", 500)
    ate_parar(gh)
    assert ativas() == {"A.md": "outra nota\n", "B.md": "texto de A\neditado\n"} and not lixeira()


def test_mudou_dos_dois_lados_alem_do_limite_libera_o_caminho(banco, monkeypatch):  # noqa: F811
    a = nota("A", body="um\n\ndois\n")
    gh = Vault()
    conectar(gh)
    rodar(gh)
    monkeypatch.setattr(G, "MAX_FILES_PER_CYCLE", 0)
    mover(a, "B")
    gh.put("A.md", "um\n\ndois no vault\n")
    nota("A", body="outra nota\n")
    rodar(gh)
    monkeypatch.setattr(G, "MAX_FILES_PER_CYCLE", 150)
    ate_parar(gh)
    assert ativas() == {"A.md": "outra nota\n", "B.md": "um\n\ndois no vault\n"} and not lixeira()


# ── achado 2: mover para um caminho que tem arquivo novo no vault ────────────────────────────────────────────────

@pytest.mark.parametrize("limite", [150, 0])
def test_mover_para_onde_ha_arquivo_novo_guarda_os_dois(banco, monkeypatch, limite):  # noqa: F811
    a = nota("A", body="do Caderno\n")
    gh = Vault()
    conectar(gh)
    rodar(gh)
    mover(a, "Novo")
    gh.put("Novo.md", b"do vault\r\n")
    monkeypatch.setattr(G, "MAX_FILES_PER_CYCLE", limite)
    rodar(gh)
    monkeypatch.setattr(G, "MAX_FILES_PER_CYCLE", 150)
    ate_parar(gh)
    assert ativas() == {"Novo.md": "do Caderno\n", "Novo (2).md": "do vault\n"} and not lixeira()
    assert gh.files["Novo (2).md"] == b"do vault\r\n"            # os bytes do vault, só com outro nome


def test_o_nome_2_tambem_pode_estar_ocupado_no_vault(banco):  # noqa: F811
    a = nota("A", body="do Caderno\n")
    gh = Vault()
    conectar(gh)
    rodar(gh)
    mover(a, "Novo")
    gh.put("Novo.md", "vault 1\n")
    gh.put("Novo (2).md", "vault 2\n")
    ate_parar(gh)
    assert ativas() == {"Novo.md": "do Caderno\n", "Novo (2).md": "vault 2\n", "Novo (3).md": "vault 1\n"}


def test_nomes_que_so_diferem_em_maiusculas(banco):  # noqa: F811
    gh = Vault({"Ideia.md": "um\n", "ideia.md": "dois\n"})
    conectar(gh)
    ate_parar(gh)
    assert sorted(ativas().values()) == ["dois\n", "um\n"] and not lixeira()


def test_arquivo_que_nao_da_para_ler_nunca_e_coberto(banco):  # noqa: F811
    a, b = nota("A", body="de A\n"), nota("B", body="de B\n")
    gh = Vault()
    conectar(gh)
    rodar(gh)
    mover(a, "Latin")
    mover(b, "A")                                                  # em cadeia: B só pode ir para A se A sair de lá
    gh.put("Latin.md", b"ol\xe1\n")
    nota("Latin", folder="Pasta", body="nova\n")
    gh.put("Pasta/Latin.md", b"\xe1\n")
    stats = rodar(gh)
    assert gh.files == {"Latin.md": b"ol\xe1\n", "Pasta/Latin.md": b"\xe1\n", "A.md": b"de A\n", "B.md": b"de B\n"}
    assert any("Latin.md" in s for s in stats["skipped"]) and not lixeira()
    gh.remove("Latin.md")
    gh.remove("Pasta/Latin.md")
    ate_parar(gh)
    assert ativas() == {"Latin.md": "de A\n", "A.md": "de B\n", "Pasta/Latin.md": "nova\n"}


# ── lixeira, trocas e respostas perdidas ─────────────────────────────────────────────────────────────────────────

def test_apagada_aqui_editada_la_e_caminho_reaproveitado(banco):  # noqa: F811
    a, b = nota("A", body="de A\n"), nota("B", body="de B\n")
    gh = Vault()
    conectar(gh)
    rodar(gh)
    T.delete_note(a["id"])
    gh.put("A.md", "de A\nvault\n")
    mover(b, "A")
    ate_parar(gh)
    assert sorted(ativas().values()) == ["de A\nvault\n", "de B\n"] and ativas()["A.md"] == "de B\n"


def test_apagado_no_vault_e_nota_igual_criada_no_lugar(banco):  # noqa: F811
    """A nota apagada não pode continuar dona do caminho: levaria junto o arquivo da nota nova."""
    nota("A", body="igual\n")
    gh = Vault()
    conectar(gh)
    rodar(gh)
    gh.remove("A.md")
    b = nota("B", body="igual\n")
    rodar(gh)
    assert lixeira() == ["A.md"]
    mover(b, "A")
    ate_parar(gh)
    assert ativas() == {"A.md": "igual\n"}


def test_restaurar_nota_cujo_arquivo_foi_apagado_no_vault(banco):  # noqa: F811
    a = nota("A", body="de A\n")
    gh = Vault()
    conectar(gh)
    rodar(gh)
    gh.remove("A.md")
    rodar(gh)
    assert T.restore_note(a["id"])["status"] == "ok"
    ate_parar(gh)
    assert ativas() == {"A.md": "de A\n"} and not lixeira()


def test_trocar_duas_notas_de_lugar(banco):  # noqa: F811
    a, b = nota("A", body="de A\n"), nota("B", body="de B\n")
    gh = Vault()
    conectar(gh)
    rodar(gh)
    mover(a, "C")
    mover(b, "A")
    mover(a, "B")
    ate_parar(gh)
    assert ativas() == {"B.md": "de A\n", "A.md": "de B\n"}


def test_resposta_perdida_nao_duplica_nem_troca(banco):  # noqa: F811
    a = nota("A", body="de A\n")
    gh = Vault()
    conectar(gh)
    rodar(gh)
    mover(a, "Z")
    nota("A", body="nova\n")
    gh.perder_resposta = True
    assert G.run(client=gh)["status"] == "error"                   # o commit entrou, mas o ciclo não soube
    ate_parar(gh)
    assert ativas() == {"Z.md": "de A\n", "A.md": "nova\n"} and not lixeira()


def test_resposta_perdida_na_troca_de_lugar(banco):  # noqa: F811
    a, b = nota("A", body="de A\n"), nota("B", body="de B\n")
    gh = Vault()
    conectar(gh)
    rodar(gh)
    mover(a, "C")
    mover(b, "A")
    mover(a, "B")
    gh.perder_resposta = True
    assert G.run(client=gh)["status"] == "error"
    ate_parar(gh)
    assert (body(a["id"]), body(b["id"])) == ("de A\n", "de B\n") and ativas() == {"B.md": "de A\n", "A.md": "de B\n"}


@pytest.mark.parametrize("variante", ["só movida", "movida e editada", "nota nova", "editada depois"])
def test_restaurar_depois_de_ciclo_interrompido_nao_recebe_texto_de_outra(banco, variante):  # noqa: F811
    """O commit entrou, mas o banco não soube; a nota restaurada não pode herdar o que passou a morar no caminho dela."""
    a, b = nota("A", body="de A\n"), nota("B", body="de B\n")
    gh = Vault()
    conectar(gh)
    rodar(gh)
    T.delete_note(b["id"])
    texto_a = "de A\n"
    if variante == "nota nova":
        nova = nota("B", body="nova\n")
    else:
        mover(a, "B")
        if variante == "movida e editada":
            texto_a = edit(a["id"], "de A\neditado\n")["body_md"]
    gh.perder_resposta = True
    assert G.run(client=gh)["status"] == "error"
    assert T.restore_note(b["id"])["status"] == "ok"
    if variante == "editada depois":
        texto_a = edit(a["id"], "de A\nmais tarde\n")["body_md"]
        gh.put("Outra.md", "o vault seguiu em frente\n")            # o commit perdido já não é o último
    ate_parar(gh)
    assert (body(a["id"]), body(b["id"])) == (texto_a, "de B\n")
    assert arquivos(gh)["B (2).md"] == "de B\n" and arquivos(gh)["B.md"] == ("nova\n" if variante == "nota nova" else texto_a)
    if variante == "nota nova":
        assert body(nova["id"]) == "nova\n"
    assert not any("conflito" in p for p in ativas()) and not lixeira()


def test_estado_antigo_com_dois_donos_se_acerta(banco):  # noqa: F811
    a, b = nota("A", body="de A\n"), nota("B", body="de B\n")
    gh = Vault()
    conectar(gh)
    rodar(gh)
    with T._cursor() as cur:   # noqa: SLF001
        cur.execute("UPDATE kurisu_notes SET git_path = 'A.md' WHERE id = %s", (b["id"],))
    gh.put("A.md", "de A\nvault\n")
    ate_parar(gh)
    assert ativas() == {"A.md": "de A\nvault\n", "B.md": "de B\n"} and body(a["id"]) == "de A\nvault\n"


# ── sorteio ──────────────────────────────────────────────────────────────────────────────────────────────────────

NOMES = ["A", "B", "C", "a", "A (2)", "P/A", "P/B"]
CODIGO = re.compile(r"t\d+x")


class Sorteio:
    """Uma sequência sorteada de ações nos dois lados, com o registro do que não pode sumir."""

    def __init__(self, semente: int, modo: str) -> None:
        self.r, self.modo, self.apagar, self.n = random.Random(semente), modo, modo != "sem apagar", 0
        self.inicio: dict[str, str] = {}      # id da nota → o primeiro código dela
        self.gh, self.vivos, self.passos = Vault(), set(), []

    def codigo(self) -> str:
        self.n += 1
        self.vivos.add(f"t{self.n}x")
        return f"t{self.n}x"

    def no_caderno(self) -> None:
        notas = [r for r in linhas() if r["deleted_at"] is None]
        acao = self.r.choice(["criar", "editar", "editar", "mover", "mover", "mover"] + ["apagar", "restaurar"] * self.apagar)
        pasta, _, nome = self.r.choice(NOMES).rpartition("/")
        self.passos.append(f"caderno {acao} {pasta}/{nome}")
        if acao == "criar" or not notas:
            nota(nome, folder=pasta, body=f"{self.codigo()}\n")
        elif acao == "restaurar":
            for r in linhas():
                if r["deleted_at"] is not None:
                    T.restore_note(r["id"])
                    break
        else:
            alvo = self.r.choice(notas)
            if acao == "editar":
                quebra = "\r\n" if "\r\n" in alvo["body_md"] else "\n"
                edit(alvo["id"], alvo["body_md"] + self.codigo() + quebra)
            elif acao == "mover":
                T.move_note(alvo["id"], folder=pasta, title=nome)    # caminho ocupado: o Caderno recusa ou numera
            else:
                T.delete_note(alvo["id"])

    def no_vault(self) -> None:
        gh, existentes = self.gh, sorted(self.gh.files)
        acoes = ["criar", "criar", "editar", "editar", "mover", "mover"] + ["apagar"] * self.apagar
        acao = self.r.choice(acoes[:4] if self.modo == "por nota" else acoes)
        destino = self.r.choice(NOMES) + ".md"
        self.passos.append(f"vault {acao} {destino}")
        if acao == "criar" or not existentes:
            if destino not in gh.files:
                quebra, bom = self.r.choice(["\n", "\r\n"]), self.r.choice(["", "\ufeff"])
                gh.put(destino, f"{bom}{self.codigo()}{quebra}")
            return
        origem = self.r.choice(existentes)
        dados = gh.files[origem]
        if acao == "editar":
            gh.put(origem, dados + self.codigo().encode() + (b"\r\n" if b"\r\n" in dados else b"\n"))
        elif acao == "mover" and destino not in gh.files:
            gh.remove(origem)
            gh.put(destino, dados)
        elif acao == "apagar":
            gh.remove(origem)
            self.vivos -= set(CODIGO.findall(dados.decode()))        # quem apagou foi o dono: isso pode sumir

    def ciclo(self) -> None:
        gh, sorte = self.gh, self.r.random()
        if sorte < 0.12:
            gh.fail_next_commit = GitError("O repositório mudou durante a sincronização.", 422)
        elif sorte < 0.24:
            gh.perder_resposta = True
        self.passos.append(f"ciclo {'recusado' if gh.fail_next_commit else 'resposta perdida' if gh.perder_resposta else ''}")
        falha = gh.fail_next_commit or gh.perder_resposta
        res = G.run(client=gh)
        gh.fail_next_commit, gh.perder_resposta = None, False
        assert res["status"] == "ok" or falha, res
        if res["status"] == "ok":
            invariante(gh)
        self.nada_sumiu()

    def nada_sumiu(self) -> None:
        tudo = " ".join([r["body_md"] for r in linhas()] + [d.decode() for d in self.gh.files.values()])
        assert self.vivos <= set(CODIGO.findall(tudo)), f"sumiu: {self.vivos - set(CODIGO.findall(tudo))}"
        if self.modo == "por nota":       # o vault só cria e acrescenta: nenhuma nota tem motivo para perder o começo dela
            for r in linhas():
                codigos = CODIGO.findall(r["body_md"])
                inicio = self.inicio.setdefault(r["id"], codigos[0])
                assert inicio in codigos, f"a nota {r['path']} perdeu {inicio} e ficou com {codigos}"

    def jogar(self) -> None:
        conectar(self.gh)
        for _ in range(self.r.randint(5, 9)):
            for _ in range(self.r.randint(1, 5)):
                self.r.choice([self.no_caderno, self.no_vault])()
                self.nada_sumiu()
            self.ciclo()
        ate_parar(self.gh)
        self.nada_sumiu()
        if not self.apagar:                                          # ninguém apagou nada: tudo está nos dois lados, fora da lixeira
            assert self.vivos <= set(CODIGO.findall(" ".join(arquivos(self.gh).values())))


def _sementes() -> list[int]:
    """As sementes pedidas; por padrão, algumas e as que já acharam erro."""
    pedidas = os.environ.get("KURISU_FUZZ_SEEDS")
    inicio, _, fim = (pedidas or "0:15").partition(":")
    return [*range(int(inicio), int(fim)), *([] if pedidas else [5328])]


@pytest.fixture()
def pool(banco, monkeypatch):  # noqa: F811
    """Reaproveitar as conexões: abrir uma por consulta tomaria quase todo o tempo do sorteio. Fecha antes de apagar o banco."""
    from agents import db
    monkeypatch.setattr(db, "_pool", None)
    monkeypatch.setenv("DB_POOL_ENABLED", "true")
    yield
    if db._pool is not None:   # noqa: SLF001
        db._pool.closeall()    # noqa: SLF001


@pytest.mark.parametrize("modo", ["sem apagar", "com apagar", "por nota"])
def test_sorteio_nunca_perde_conteudo(pool, monkeypatch, modo):
    for semente in _sementes():
        with T._cursor() as cur:   # noqa: SLF001
            cur.execute("DELETE FROM kurisu_notes")
            cur.execute("UPDATE kurisu_git_state SET enabled = FALSE, last_commit_sha = NULL, history = '[]'::jsonb WHERE id = 1")
        jogo = Sorteio(semente, modo)
        monkeypatch.setattr(G, "MAX_FILES_PER_CYCLE", jogo.r.choice([1, 3, 150]))
        monkeypatch.setattr(G, "MAX_READS_PER_CYCLE", jogo.r.choice([1, 2, 500]))
        try:
            jogo.jogar()
        except Exception as exc:
            raise AssertionError(f"semente {semente}: {exc}\n" + "\n".join(jogo.passos)) from exc


# ── pasta somente leitura e edição no meio do ciclo ──────────────────────────────────────────────────────────────

def test_mover_para_pasta_somente_leitura_nao_cobre_o_arquivo_de_la(banco, monkeypatch):  # noqa: F811
    a = nota("A", body="de A\n")
    gh = Vault()
    conectar(gh)
    rodar(gh)
    monkeypatch.setenv("NOTES_GIT_READONLY", "Fixa")
    mover(a, "Regra", pasta="Fixa")
    gh.put("Fixa/Regra.md", "do vault\n")
    rodar(gh)
    assert gh.text("Fixa/Regra.md") == "do vault\n" and gh.text("A.md") == "de A\n"
    assert sorted(ativas().values()) == ["de A\n", "do vault\n"]
    assert rodar(gh).get("idle") and G.status()["pending"] == 0
    gh.put("Fixa/Regra.md", "do vault, novo\n")                    # e a nota importada continua recebendo o que muda lá
    rodar(gh)
    assert sorted(ativas().values()) == ["de A\n", "do vault, novo\n"]


def test_edicao_no_meio_do_ciclo_nao_e_coberta_pelo_vault(banco, monkeypatch):  # noqa: F811
    a = nota("A", body="um\n\ndois\n")
    gh = Vault()
    conectar(gh)
    rodar(gh)
    gh.put("A.md", "um\n\ndois no vault\n")
    ler, vez = gh.blob, iter([True])

    def ler_enquanto_ele_digita(sha):
        if next(vez, False):
            edit(a["id"], "um no Caderno\n\ndois\n")
        return ler(sha)

    monkeypatch.setattr(gh, "blob", ler_enquanto_ele_digita)
    ate_parar(gh)
    assert ativas() == {"A.md": "um no Caderno\n\ndois no vault\n"}


def test_nota_apagada_com_arquivo_mantido_nao_prende_o_ciclo(banco):  # noqa: F811
    a = nota("A", body="de A\n")
    gh = Vault()
    conectar(gh)
    rodar(gh)
    T.delete_note(a["id"])
    gh.put("A.md", "de A\nvault\n")
    rodar(gh)
    assert rodar(gh).get("idle") and gh.text("A.md") == "de A\nvault\n"
    assert T.restore_note(a["id"])["status"] == "ok"               # restaurar traz o que mudou no vault
    ate_parar(gh)
    assert ativas() == {"A.md": "de A\nvault\n"}


def test_arquivo_ilegivel_nao_enche_o_historico(banco):  # noqa: F811
    gh = Vault({"Latin.md": b"\xe1\n"})
    conectar(gh)
    nota("Latin", body="nova\n")
    for _ in range(3):
        rodar(gh)
    assert len(G.status()["history"]) == 1


def test_somente_leitura_na_lixeira_solta_o_caminho_que_sumiu(banco, monkeypatch):  # noqa: F811
    monkeypatch.setenv("NOTES_GIT_READONLY", "Fixa")
    gh = Vault({"Fixa/Regra.md": "velha\n"})
    conectar(gh)
    rodar(gh)
    T.delete_note(next(r["id"] for r in linhas()))
    gh.remove("Fixa/Regra.md")
    rodar(gh)
    gh.put("Fixa/Regra.md", "nova\n")
    rodar(gh)
    assert ativas() == {"Fixa/Regra.md": "nova\n"}
