"""Integrações da Futaba em PostgreSQL descartável (DATABASE_URL de teste)."""
import os
import uuid
from pathlib import Path
from unittest.mock import patch
import pytest

pytestmark = pytest.mark.skipif(not os.environ.get('FUTABA_TEST_DATABASE_URL'), reason='Banco descartável não configurado')

@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', os.environ['FUTABA_TEST_DATABASE_URL'])
    monkeypatch.setenv('DB_POOL_ENABLED', 'false')
    from agents.futaba import schema
    from agents.komi import schema as komi_schema
    from agents.db import run_dml
    assert schema.ensure_schema(force=True)
    assert komi_schema.ensure_schema(force=True)
    run_dml('TRUNCATE person_links, play_logs, games, people CASCADE')
    yield


def test_sessao_e_komi_na_mesma_transacao(db):
    from agents.db import run_dml, run_select
    from agents.futaba import tools
    pid = str(uuid.uuid4())
    run_dml('INSERT INTO people (id, name, normalizado) VALUES (%s, %s, %s)', (pid, 'Ana', 'ana'))
    with patch.object(tools, '_touch_calendar'), patch.object(tools, '_push_note'):
        game = tools.add_game(title='Hades', enrich_metadata=False, recommender_person_ids=[pid])['game']
        session = tools.log_play(game['id'], duration_minutes=30, person_ids=[pid])['log']
    links = run_select('SELECT entity_type, entity_id FROM person_links ORDER BY entity_type')
    assert {(row['entity_type'], row['entity_id']) for row in links} == {('game', game['id']), ('game_play_log', session['id'])}
    assert tools._get_komi_people('game', game['id'])[0]['name'] == 'Ana'


def test_rollback_vinculo_falho(db):
    from agents.db import run_select
    from agents.futaba import tools
    with patch('agents.komi.integration.sync_people', side_effect=RuntimeError('falha')):
        with pytest.raises(RuntimeError), patch.object(tools, '_touch_calendar'):
            tools.add_game(title='Rollback', enrich_metadata=False, recommender_person_ids=['123'])
    assert run_select("SELECT id FROM games WHERE title = 'Rollback'") == []


def test_caderno_cria_nota_e_ignora_sessao_excluida(db):
    from agents.db import run_dml, run_select
    from agents.futaba import tools, notes_bridge
    from agents.kurisu.notes import schema as notes_schema
    assert notes_schema.ensure_schema(force=True)
    with patch.object(tools, '_touch_calendar'), patch.object(tools, '_push_note'):
        game = tools.add_game(title='Celeste', enrich_metadata=False)['game']
        log = tools.log_play(game['id'], duration_minutes=30, notes='texto da sessão')['log']
        run_dml('UPDATE games SET review = %s WHERE id = %s', ('Gostei muito', game['id']))
        run_dml('UPDATE play_logs SET deleted = TRUE WHERE id = %s', (log['id'],))
    assert notes_bridge.push_game_note(game['id'])
    notes = run_select("SELECT n.body_md FROM kurisu_notes n JOIN kurisu_note_entities e ON e.note_id=n.id WHERE e.agent=%s AND e.entity_id=%s", ('futaba', game['id']))
    assert len(notes) == 1
    assert 'Gostei muito' in notes[0]['body_md']
    assert 'texto da sessão' not in notes[0]['body_md']


def test_steam_primeira_sincronizacao_e_delta_idempotente(db, monkeypatch):
    from agents.futaba import steam_sync
    from agents.db import run_select
    monkeypatch.setenv('STEAM_API_KEY', 'fake')
    monkeypatch.setenv('STEAM_ID64', 'fake')
    sample = {'appid': 1234, 'name': 'Hades', 'playtime_forever': 600}
    with patch.object(steam_sync, '_fetch_recent_games', return_value=[sample]), patch.object(steam_sync, '_fetch_owned_games', return_value=[sample]), patch.object(steam_sync, '_fetch_achievements', return_value=(0, 0)), patch.object(steam_sync, 'enrich_game_metadata', return_value={}):
        assert steam_sync.sync_steam()['status'] == 'ok'
        assert run_select('SELECT id FROM play_logs') == []
        sample['playtime_forever'] = 630
        steam_sync.sync_steam()
        steam_sync.sync_steam()
    assert run_select('SELECT duration_minutes FROM play_logs')[0]['duration_minutes'] == 30
    assert run_select('SELECT steam_minutes FROM games')[0]['steam_minutes'] == 630


def test_calendario_tetos_por_categoria_e_lembrete_kaguya(db):
    """Muitas sessões não podem esconder lançamentos e marcos; lembrete cria tarefa na Kaguya."""
    from datetime import date
    from agents.db import run_dml, run_select
    from agents.futaba import calendar_provider as cp, tools
    with patch.object(tools, '_touch_calendar'), patch.object(tools, '_push_note'):
        g = tools.add_game(title='Muito Jogado', enrich_metadata=False)['game']
        lan = tools.add_game(title='Em Breve', status='wishlist', enrich_metadata=False)['game']
    run_dml("UPDATE games SET release_date=%s, date_finished=%s WHERE id=%s", ('2026-06-20', '2026-06-25', lan['id']))
    # 600 sessões no mesmo mês (mais que o teto antigo único de 500)
    run_dml(
        "INSERT INTO play_logs (id, game_id, game_title, played_date, duration_minutes) "
        "SELECT gen_random_uuid(), %s, 'Muito Jogado', DATE '2026-06-01' + (i %% 28), 10 FROM generate_series(1,600) i",
        (g['id'],),
    )
    evs = cp.get_calendar_events(date(2026, 6, 1), date(2026, 6, 30))
    kinds = [e['kind'] for e in evs]
    assert kinds.count('session') == cp._MAX_SESSIONS
    assert 'release' in kinds and 'milestone' in kinds
    hub = cp.list_calendar_events('2026-06-01', '2026-06-30')
    assert {e['cal'] for e in hub} == {'futaba'} and all(e['all_day'] for e in hub)
    # Espelho Google conhece a fonte
    from agents.kaguya import gcal
    assert 'futaba' in gcal.MIRRORED_SOURCES
    # Lembrete pela create_task de verdade (um mock aceitava qualquer parâmetro e escondia o erro).
    # As tabelas da Kaguya são criadas aqui, como o setup do projeto faz; conftest.py desliga o Google Agenda.
    run_dml((Path(__file__).parents[2] / 'agents/kaguya/schema_tasks_pg.sql').read_text(encoding='utf-8'))
    r = tools.create_game_reminder('Em Breve', '2026-06-19', note='pré-carregar')
    assert r['status'] == 'ok', r
    tarefa = run_select('SELECT title, description, due_date::text AS dia FROM tasks WHERE id = %s', (r['reminder']['id'],))[0]
    assert tarefa == {'title': 'Em Breve — pré-carregar', 'description': 'pré-carregar', 'dia': '2026-06-19'}
    # Recusa da Kaguya chega a quem pediu, em vez de virar um falso "deu certo".
    with patch('agents.kaguya.tools.create_task', return_value={'status': 'error', 'message': 'Lista não encontrada.'}):
        r = tools.create_game_reminder('Em Breve', '2026-06-19')
    assert r == {'status': 'error', 'message': 'Lista não encontrada.'}
