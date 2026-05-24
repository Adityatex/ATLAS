import os
import sys
import tempfile

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from core.persona import PersonaManager, PERSONAS


class FakeBrain:
    """Minimal stub that records set_system_prompt / clear_history calls."""
    def __init__(self):
        self.prompt = None
        self.history_cleared = False

    def set_system_prompt(self, prompt):
        self.prompt = prompt

    def clear_history(self):
        self.history_cleared = True


def _tmp_db():
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.unlink(path)  # PersonaManager will create it
    return path


def _cleanup(path):
    """Best-effort cleanup — SQLite journal files may briefly lock on Windows."""
    import gc
    gc.collect()
    for p in (path, path + "-journal", path + "-wal", path + "-shm"):
        try:
            if os.path.exists(p):
                os.unlink(p)
        except PermissionError:
            pass


def test_default_is_butler():
    db = _tmp_db()
    try:
        pm = PersonaManager(brain=None, db_path=db, default="butler")
        assert pm.current == "butler", f"Expected butler, got {pm.current}"
        assert "butler" in pm.system_prompt.lower() or "Sir" in pm.system_prompt
    finally:
        _cleanup(db)


def test_switch_to_friend():
    db = _tmp_db()
    brain = FakeBrain()
    try:
        pm = PersonaManager(brain=brain, db_path=db, default="butler")
        assert pm.current == "butler"

        ack = pm.switch("friend")
        assert pm.current == "friend"
        assert "casual" in ack.lower() or "friend" in ack.lower()
        assert brain.history_cleared is True
        assert "witty" in pm.system_prompt.lower() or "sarcastic" in pm.system_prompt.lower()
    finally:
        _cleanup(db)


def test_switch_back_to_butler():
    db = _tmp_db()
    brain = FakeBrain()
    try:
        pm = PersonaManager(brain=brain, db_path=db, default="butler")
        pm.switch("friend")
        brain.history_cleared = False  # Reset flag

        ack = pm.switch("butler")
        assert pm.current == "butler"
        assert "Sir" in ack or "Butler" in ack
        assert brain.history_cleared is True
        assert "Sir" in pm.system_prompt
    finally:
        _cleanup(db)


def test_invalid_persona_rejected():
    db = _tmp_db()
    try:
        pm = PersonaManager(brain=None, db_path=db, default="butler")
        ack = pm.switch("villain")
        assert pm.current == "butler", "Should not have switched to invalid persona"
        assert "not familiar" in ack.lower() or "available" in ack.lower()
    finally:
        _cleanup(db)


def test_same_persona_no_op():
    db = _tmp_db()
    brain = FakeBrain()
    try:
        pm = PersonaManager(brain=brain, db_path=db, default="butler")
        ack = pm.switch("butler")
        assert pm.current == "butler"
        assert brain.history_cleared is False, "Should not clear history when switching to same persona"
    finally:
        _cleanup(db)


def test_persistence_across_instantiation():
    db = _tmp_db()
    try:
        pm1 = PersonaManager(brain=None, db_path=db, default="butler")
        pm1.switch("friend")
        assert pm1.current == "friend"

        # Re-instantiate — should load 'friend' from SQLite
        pm2 = PersonaManager(brain=None, db_path=db, default="butler")
        assert pm2.current == "friend", f"Expected friend after reload, got {pm2.current}"
    finally:
        _cleanup(db)


def test_list_personas():
    db = _tmp_db()
    try:
        pm = PersonaManager(brain=None, db_path=db)
        available = pm.list_personas()
        assert "butler" in available
        assert "friend" in available
        assert len(available) == 2
    finally:
        _cleanup(db)


def test_brain_prompt_injection():
    db = _tmp_db()
    brain = FakeBrain()
    try:
        pm = PersonaManager(brain=brain, db_path=db, default="butler")
        # On init, should have pushed the butler prompt
        assert brain.prompt is not None
        assert "Sir" in brain.prompt

        pm.switch("friend")
        assert "witty" in brain.prompt.lower() or "sarcastic" in brain.prompt.lower()
    finally:
        _cleanup(db)


if __name__ == "__main__":
    tests = [
        test_default_is_butler,
        test_switch_to_friend,
        test_switch_back_to_butler,
        test_invalid_persona_rejected,
        test_same_persona_no_op,
        test_persistence_across_instantiation,
        test_list_personas,
        test_brain_prompt_injection,
    ]
    for test in tests:
        test()
        print(f"{test.__name__}: PASS")
    print(f"\nAll {len(tests)} tests passed.")
