from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
main = (ROOT / "main.py").read_text(encoding="utf-8")
prompt = (ROOT / "core" / "prompt.txt").read_text(encoding="utf-8")
installer = (ROOT / "INSTALAR_JARVIS_DESKTOP.bat").read_text(encoding="utf-8")
builder = (ROOT / "BUILD_JARVIS_EXE.bat").read_text(encoding="utf-8")
mission = (ROOT / "actions" / "mission_agent.py").read_text(encoding="utf-8")

assert "Say a brief natural goodbye to the user" not in main
shutdown = main[main.index('elif name == "shutdown_jarvis":'):main.index('elif self._action_registry.has(name):')]
assert "send_client_content" not in shutdown, "shutdown must not request a second farewell"
assert "single goodbye already in progress" in shutdown
assert "exactly one brief" in main
assert "execute_mission" in prompt and "multi-step goal" in prompt
assert "execute_mission" in mission and "F12" in mission
assert "GetFolderPath('Startup')" in installer and "JARVIS.lnk" in installer
assert "--windowed" in builder and "--onedir" in builder
print("Desktop/agent updates: checks passed")
