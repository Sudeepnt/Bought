"""The AI editor: a supported headless client on this server, and nothing else.

Off until the owner approves it. The client gets the prompt and a JSON schema; it has no tools, no web, no project files and
none of the server's other keys, because the prompt contains text from other people's websites.

  BOUGHT_EDITOR            codex | claude. Empty: no AI access, the paper waits at "needs AI access".
  BOUGHT_EDITOR_BILLING    subscription (the client's own saved sign-in) | api (a key, charged per use)
  BOUGHT_EDITOR_PAID_OK    must be "yes" before a key that costs money is used
  BOUGHT_EDITOR_MAX_USD    limit per edition for paid use (claude reports dollars)
  BOUGHT_EDITOR_MAX_TOKENS limit per edition, any client (default 3,000,000)
  BOUGHT_EDITOR_MODEL, BOUGHT_EDITOR_EFFORT, BOUGHT_EDITOR_BIN   optional
  BOUGHT_EDITOR_HOME       where the client keeps its sign-in (default /var/lib/bought-editor), outside backups and Git
Keys: CODEX_API_KEY, or ANTHROPIC_API_KEY / CLAUDE_CODE_OAUTH_TOKEN, in /etc/bought/editor.env (root only).
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import tempfile
import threading
from pathlib import Path

CLIENTS = ("codex", "claude")
# Everything in the client that can act, read files or reach the network by itself.
CODEX_OFF = ("shell_tool", "unified_exec", "apps", "plugins", "remote_plugin", "browser_use", "browser_use_external", "computer_use", "hooks",
             "image_generation", "multi_agent", "goals", "view_image", "tool_suggest", "in_app_browser", "workspace_dependencies")


class AccessNeeded(Exception):
    """Nothing is wrong with the edition: the owner has not given AI access yet."""


class BudgetReached(Exception):
    """The limit the owner set for one edition is used up."""


class EditorError(RuntimeError):
    """The client failed or answered badly. Worth another try later."""


def settings(env=None):
    env = os.environ if env is None else env
    number = lambda key, default: float(env.get(key) or default)
    return dict(client=(env.get("BOUGHT_EDITOR") or "").strip().lower(), billing=(env.get("BOUGHT_EDITOR_BILLING") or "").strip().lower(),
                paid_ok=(env.get("BOUGHT_EDITOR_PAID_OK") or "").strip().lower() == "yes",
                max_usd=number("BOUGHT_EDITOR_MAX_USD", 0), max_tokens=int(number("BOUGHT_EDITOR_MAX_TOKENS", 3_000_000)),
                model=env.get("BOUGHT_EDITOR_MODEL") or "", effort=env.get("BOUGHT_EDITOR_EFFORT") or "medium",
                binary=env.get("BOUGHT_EDITOR_BIN") or "", home=env.get("BOUGHT_EDITOR_HOME") or "/var/lib/bought-editor",
                timeout=int(number("BOUGHT_EDITOR_TIMEOUT", 1200)))


def problem(env=None):
    """One plain sentence about what is missing, or None when the editor may run."""
    env = os.environ if env is None else env
    s = settings(env)
    if not s["client"]:
        return "AI access is not approved yet: choose codex or claude for this server (BOUGHT_EDITOR)."
    if s["client"] not in CLIENTS:
        return "BOUGHT_EDITOR must be codex or claude."
    if s["billing"] not in ("subscription", "api"):
        return "BOUGHT_EDITOR_BILLING must say subscription or api."
    if not shutil.which(s["binary"] or s["client"], path=env.get("PATH")):
        return f"The {s['client']} program is not installed on this server."
    if s["billing"] == "api":
        if not s["paid_ok"]:
            return "Paid AI use is not approved (BOUGHT_EDITOR_PAID_OK)."
        if s["client"] == "claude" and s["max_usd"] <= 0:
            return "Set the most one edition may cost (BOUGHT_EDITOR_MAX_USD)."
        if not env.get("CODEX_API_KEY" if s["client"] == "codex" else "ANTHROPIC_API_KEY"):
            return "The AI key is missing from /etc/bought/editor.env."
    elif s["client"] == "codex":
        if not (Path(s["home"]) / ".codex" / "auth.json").is_file():
            return "Codex is not signed in on this server."
    elif not env.get("CLAUDE_CODE_OAUTH_TOKEN"):
        return "Claude is not signed in on this server (CLAUDE_CODE_OAUTH_TOKEN from `claude setup-token`)."
    return None


class Usage:
    """Tokens and dollars spent on one edition, saved after every call so a restart cannot spend the limit twice."""

    def __init__(self, path):
        self.path, self._lock = Path(path), threading.Lock()

    def total(self):
        try:
            return json.loads(self.path.read_text())
        except FileNotFoundError:
            return dict(calls=0, input_tokens=0, output_tokens=0, usd=0.0)

    def add(self, input_tokens, output_tokens, usd):
        with self._lock:
            t = self.total()
            t.update(calls=t["calls"] + 1, input_tokens=t["input_tokens"] + input_tokens,
                     output_tokens=t["output_tokens"] + output_tokens, usd=round(t["usd"] + (usd or 0), 4))
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(t, indent=1))
            os.replace(tmp, self.path)


def client_env(s, env):
    """Only what the client itself needs. The mail, storage, admin and social keys stay out of it."""
    keep = {k: env[k] for k in ("PATH", "LANG", "LC_ALL", "TZ", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS") if env.get(k)}
    keep.update(HOME=s["home"], NO_COLOR="1")
    if s["client"] == "codex":
        keep["CODEX_HOME"] = str(Path(s["home"]) / ".codex")
        if s["billing"] == "api":
            keep["CODEX_API_KEY"] = env["CODEX_API_KEY"]
    else:
        keep.update(CLAUDE_CONFIG_DIR=str(Path(s["home"]) / ".claude"), CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1")
        name = "ANTHROPIC_API_KEY" if s["billing"] == "api" else "CLAUDE_CODE_OAUTH_TOKEN"
        keep[name] = env[name]
    return keep


def command(s, system, schema_file, answer_file, folder, left_usd):
    binary = s["binary"] or s["client"]
    if s["client"] == "codex":
        cmd = [binary, "exec", "--skip-git-repo-check", "--ephemeral", "--ignore-user-config", "--ignore-rules", "--sandbox", "read-only",
               "--web-search", "disabled", "--no-subagents", "--color", "never", "--json", "--effort", s["effort"],
               "--output-schema", str(schema_file), "-o", str(answer_file), "-C", str(folder)]
        for feature in CODEX_OFF:
            cmd += ["--disable", feature]
        return cmd + (["-m", s["model"]] if s["model"] else []) + ["-"]
    cmd = [binary, "-p", "--output-format", "json", "--json-schema", Path(schema_file).read_text(), "--tools", "", "--strict-mcp-config",
           "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence", "--permission-prompts", "none",
           "--system-prompt", system, "--effort", s["effort"]]
    if s["billing"] == "api":
        cmd += ["--max-budget-usd", f"{max(0.01, left_usd):.2f}"]
    return cmd + (["--model", s["model"]] if s["model"] else [])


def _codex_tokens(stdout):
    given = made = 0
    for line in stdout.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        use = row.get("usage") if isinstance(row, dict) else None
        if isinstance(use, dict):
            given += int(use.get("input_tokens") or 0)
            made += int(use.get("output_tokens") or 0)
    return given, made


def _run(cmd, prompt, env, folder, timeout):
    """The client starts helpers of its own: stop the whole group when it takes too long."""
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=folder, text=True, start_new_session=True)
    try:
        out, err = p.communicate(prompt, timeout=timeout)
    except BaseException:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        p.communicate()
        raise
    return p.returncode, out, err


def ask(system, prompt, schema, usage, env=None):
    """One question, one JSON answer that matches the schema's shape. Raises AccessNeeded, BudgetReached or EditorError."""
    env = dict(os.environ if env is None else env)
    why = problem(env)
    if why:
        raise AccessNeeded(why)
    s, spent = settings(env), usage.total()
    if spent["input_tokens"] + spent["output_tokens"] >= s["max_tokens"]:
        raise BudgetReached(f"The AI limit of {s['max_tokens']:,} tokens for this edition is used up.")
    if s["billing"] == "api" and s["max_usd"] and spent["usd"] >= s["max_usd"]:
        raise BudgetReached(f"The AI limit of ${s['max_usd']:g} for this edition is used up.")
    with tempfile.TemporaryDirectory(prefix="bought-editor-") as tmp:
        folder = Path(tmp) / "empty"
        folder.mkdir()
        schema_file, answer_file = Path(tmp) / "schema.json", Path(tmp) / "answer.json"
        schema_file.write_text(json.dumps(schema))
        cmd = command(s, system, schema_file, answer_file, folder, s["max_usd"] - spent["usd"])
        text = prompt if s["client"] == "claude" else f"{system}\n\n{prompt}"
        try:
            code, out, err = _run(cmd, text, client_env(s, env), folder, s["timeout"])
        except subprocess.TimeoutExpired:
            usage.add(0, 0, 0)
            raise EditorError(f"No answer within {s['timeout'] // 60} minutes") from None
        if s["client"] == "codex":
            given, made = _codex_tokens(out)
            usage.add(given, made, 0)
            if code or not answer_file.is_file():
                raise EditorError(f"codex stopped with code {code}: {(err or out).strip()[-300:]}")
            answer = answer_file.read_text()
            try:
                return json.loads(answer)
            except ValueError:
                raise EditorError("codex did not answer in the agreed format") from None
        try:
            reply = json.loads(out)
        except ValueError:
            usage.add(0, 0, 0)
            raise EditorError(f"claude stopped with code {code}: {(err or out).strip()[-300:]}") from None
        use = reply.get("usage") or {}
        given = sum(int(use.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        usage.add(given, int(use.get("output_tokens") or 0), reply.get("total_cost_usd") if s["billing"] == "api" else 0)
        if code or reply.get("is_error") or not isinstance(reply.get("structured_output"), dict):
            raise EditorError(f"claude gave no usable answer: {str(reply.get('result') or err)[-300:]}")
        return reply["structured_output"]
