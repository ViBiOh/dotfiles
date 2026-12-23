import { spawn } from "node:child_process";
import { existsSync, realpathSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, isAbsolute, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import {
  type ExtensionAPI,
  type SessionEntry,
  isToolCallEventType,
} from "@earendil-works/pi-coding-agent";

const HOOKS_DIR = resolveHooksDir();
const ABSOLUTE_PATH_PATTERN = /(?<![\w.])(\/(?:home|Users|tmp|opt|srv|workspace)[^\s'"`;|&()<>:*]*)/g;
const GO_GUIDELINES = ["SKILL.md", "concurrency.md", "idioms.md"];
const MAX_DASH_RETRIES = 2;

interface HookResult {
  code: number;
  stdout: string;
  stderr: string;
}

function resolveHooksDir(): string {
  const currentDir = dirname(fileURLToPath(import.meta.url));
  const agentHooksDir = resolve(currentDir, "../hooks");

  if (existsSync(agentHooksDir)) {
    return agentHooksDir;
  }

  return resolve(dirname(realpathSync(fileURLToPath(import.meta.url))), "../../../.config/hooks");
}

function resolveToolPath(rawPath: string, cwd: string): string {
  const cleaned = rawPath.startsWith("@") ? rawPath.slice(1) : rawPath;

  if (cleaned === "~") {
    return homedir();
  }

  if (cleaned.startsWith("~/")) {
    return join(homedir(), cleaned.slice(2));
  }

  return isAbsolute(cleaned) ? cleaned : resolve(cwd, cleaned);
}

function runHook(
  scriptName: string,
  payload: unknown,
  timeoutMs: number,
  signal?: AbortSignal,
): Promise<HookResult> {
  const scriptPath = join(HOOKS_DIR, scriptName);

  return new Promise((resolvePromise) => {
    const child = spawn(scriptPath, [], {
      stdio: ["pipe", "pipe", "pipe"],
    });

    let stdout = "";
    let stderr = "";
    let settled = false;

    const finish = (code: number) => {
      if (settled) {
        return;
      }

      settled = true;
      clearTimeout(timer);
      signal?.removeEventListener("abort", onAbort);
      resolvePromise({ code, stdout, stderr });
    };

    const onAbort = () => {
      child.kill("SIGTERM");
      finish(1);
    };

    const timer = setTimeout(() => {
      child.kill("SIGTERM");
      stderr += `\nHook ${scriptName} timed out after ${timeoutMs}ms`;
      finish(1);
    }, timeoutMs);

    if (signal) {
      if (signal.aborted) {
        child.kill("SIGTERM");
        finish(1);
        return;
      }

      signal.addEventListener("abort", onAbort, { once: true });
    }

    child.stdout.on("data", (chunk) => {
      stdout += String(chunk);
    });

    child.stderr.on("data", (chunk) => {
      stderr += String(chunk);
    });

    child.on("error", (error) => {
      stderr += String(error);
      finish(1);
    });

    child.on("close", (code) => {
      finish(code ?? 1);
    });

    child.stdin.end(JSON.stringify(payload));
  });
}

function extractStringValues(value: unknown, output: string[]): void {
  if (typeof value === "string") {
    output.push(value);
    return;
  }

  if (Array.isArray(value)) {
    for (const item of value) {
      extractStringValues(item, output);
    }
    return;
  }

  if (value && typeof value === "object") {
    for (const item of Object.values(value)) {
      extractStringValues(item, output);
    }
  }
}

function hasReadGoGuidelines(entries: SessionEntry[], cwd: string): boolean {
  let startIndex = 0;

  for (let i = entries.length - 1; i >= 0; i -= 1) {
    if (entries[i].type === "compaction") {
      startIndex = i + 1;
      break;
    }
  }

  const failedToolCallIds = new Set<string>();
  const readPaths: string[] = [];

  for (let i = startIndex; i < entries.length; i += 1) {
    const entry = entries[i];
    if (entry.type !== "message") {
      continue;
    }

    if (entry.message.role === "toolResult" && entry.message.isError) {
      failedToolCallIds.add(entry.message.toolCallId);
    }
  }

  for (let i = startIndex; i < entries.length; i += 1) {
    const entry = entries[i];
    if (entry.type !== "message" || entry.message.role !== "assistant") {
      continue;
    }

    for (const block of entry.message.content) {
      if (block.type !== "toolCall" || block.name !== "read") {
        continue;
      }

      if (failedToolCallIds.has(block.id)) {
        continue;
      }

      const rawPath = block.arguments.path;
      if (typeof rawPath === "string" && rawPath.length > 0) {
        readPaths.push(resolveToolPath(rawPath, cwd));
      }
    }
  }

  return GO_GUIDELINES.every((fileName) =>
    readPaths.some((filePath) => filePath.endsWith(`go-review/${fileName}`)),
  );
}

function collectExploredPaths(entries: SessionEntry[], cwd: string): string[] {
  const paths = new Set<string>();

  for (const entry of entries) {
    if (entry.type !== "message" || entry.message.role !== "assistant") {
      continue;
    }

    for (const block of entry.message.content) {
      if (block.type !== "toolCall") {
        continue;
      }

      const rawPath = block.arguments.path;
      if (typeof rawPath === "string" && rawPath.length > 0) {
        paths.add(resolveToolPath(rawPath, cwd));
      }

      const strings: string[] = [];
      extractStringValues(block.arguments, strings);
      for (const text of strings) {
        for (const match of text.matchAll(ABSOLUTE_PATH_PATTERN)) {
          paths.add(match[1]);
        }
      }
    }
  }

  return Array.from(paths);
}

function collectEditedGoFilesSinceLastUser(entries: SessionEntry[], cwd: string): string[] {
  let startIndex = 0;

  for (let i = entries.length - 1; i >= 0; i -= 1) {
    const entry = entries[i];
    if (entry.type === "message" && entry.message.role === "user") {
      startIndex = i + 1;
      break;
    }
  }

  const files = new Set<string>();

  for (let i = startIndex; i < entries.length; i += 1) {
    const entry = entries[i];
    if (entry.type !== "message" || entry.message.role !== "assistant") {
      continue;
    }

    for (const block of entry.message.content) {
      if (block.type !== "toolCall") {
        continue;
      }

      if (block.name !== "edit" && block.name !== "write") {
        continue;
      }

      const rawPath = block.arguments.path;
      if (typeof rawPath === "string" && rawPath.endsWith(".go")) {
        files.add(resolveToolPath(rawPath, cwd));
      }
    }
  }

  return Array.from(files);
}

function extractLastAssistantText(entries: SessionEntry[]): string {
  for (let i = entries.length - 1; i >= 0; i -= 1) {
    const entry = entries[i];
    if (entry.type !== "message" || entry.message.role !== "assistant") {
      continue;
    }

    const parts: string[] = [];
    for (const block of entry.message.content) {
      if (block.type === "text" && block.text.length > 0) {
        parts.push(block.text);
      }
    }

    return parts.join("\n");
  }

  return "";
}

function parseJsonBlockReason(stdout: string): string | null {
  const trimmed = stdout.trim();
  if (!trimmed) {
    return null;
  }

  try {
    const parsed = JSON.parse(trimmed) as { decision?: string; reason?: string };
    if (parsed.decision === "block" && typeof parsed.reason === "string" && parsed.reason.length > 0) {
      return parsed.reason;
    }
  } catch {
    return null;
  }

  return null;
}

function parseAdditionalContext(stdout: string): string | null {
  const trimmed = stdout.trim();
  if (!trimmed) {
    return null;
  }

  try {
    const parsed = JSON.parse(trimmed) as {
      hookSpecificOutput?: { additionalContext?: string };
    };
    const context = parsed.hookSpecificOutput?.additionalContext;
    if (typeof context === "string" && context.length > 0) {
      return context;
    }
  } catch {
    return null;
  }

  return null;
}

export default function (pi: ExtensionAPI) {
  let goLintCheckedOnSettle = false;
  let dashRetryCount = 0;

  pi.on("before_agent_start", async (event) => {
    if (event.messageType === "user") {
      goLintCheckedOnSettle = false;
      dashRetryCount = 0;
    }
  });

  pi.on("tool_call", async (event, ctx) => {
    if (
      isToolCallEventType("read", event) ||
      isToolCallEventType("grep", event) ||
      isToolCallEventType("find", event) ||
      isToolCallEventType("ls", event)
    ) {
      const rawPath = event.input.path;
      if (typeof rawPath === "string" && rawPath.length > 0) {
        const target = resolveToolPath(rawPath, ctx.cwd);
        const result = await runHook(
          "env-policy.sh",
          { tool_input: { file_path: target, path: target } },
          10_000,
          ctx.signal,
        );

        if (result.code !== 0) {
          return {
            block: true,
            reason: result.stderr.trim() || `Blocked: ${target}`,
          };
        }
      }

      return;
    }

    if (isToolCallEventType("bash", event)) {
      const payload = {
        tool_input: { command: event.input.command },
        cwd: ctx.cwd,
      };

      for (const scriptName of ["shell-policy.py", "git-policy.py", "gh-api-policy.py"]) {
        const result = await runHook(scriptName, payload, 10_000, ctx.signal);
        if (result.code !== 0) {
          return {
            block: true,
            reason: result.stderr.trim() || `Blocked by ${scriptName}`,
          };
        }
      }

      return;
    }

    if (isToolCallEventType("edit", event) || isToolCallEventType("write", event)) {
      const target = resolveToolPath(event.input.path, ctx.cwd);
      if (target.endsWith(".go") && !hasReadGoGuidelines(ctx.sessionManager.getBranch(), ctx.cwd)) {
        return {
          block: true,
          reason:
            "BLOCKED: read ~/.pi/agent/skills/go-review/SKILL.md, concurrency.md and idioms.md before editing any .go file. Reading them after writing the code does not count. Read all three now, then retry the edit.",
        };
      }
    }
  });

  pi.on("tool_result", async (event, ctx) => {
    if (event.isError) {
      return;
    }

    if (event.toolName !== "edit" && event.toolName !== "write") {
      return;
    }

    const rawPath = event.input.path;
    if (typeof rawPath !== "string" || rawPath.length === 0) {
      return;
    }

    const target = resolveToolPath(rawPath, ctx.cwd);

    if (target.endsWith(".md")) {
      const exploredPaths = collectExploredPaths(ctx.sessionManager.getBranch(), ctx.cwd);
      const result = await runHook(
        "md-refs-check.py",
        {
          tool_input: { file_path: target },
          cwd: ctx.cwd,
          explored_paths: exploredPaths,
        },
        60_000,
        ctx.signal,
      );

      if (result.code === 2 && result.stderr.trim()) {
        return {
          content: [...event.content, { type: "text", text: `\n${result.stderr.trim()}` }],
          isError: true,
        };
      }

      return;
    }

    if (target.endsWith(".go")) {
      const result = await runHook(
        "go-lint.sh",
        {
          hook_event_name: "PostToolUse",
          tool_input: { file_path: target },
        },
        180_000,
        ctx.signal,
      );

      if (result.code === 2 && result.stderr.trim()) {
        return {
          content: [...event.content, { type: "text", text: `\n${result.stderr.trim()}` }],
          isError: true,
        };
      }

      const additionalContext = parseAdditionalContext(result.stdout);
      if (additionalContext) {
        return {
          content: [...event.content, { type: "text", text: `\n${additionalContext}` }],
        };
      }
    }
  });

  pi.on("agent_before_settle", async (event, ctx) => {
    if (event.outcome !== "completed") {
      return;
    }

    const branch = ctx.sessionManager.getBranch();

    if (!goLintCheckedOnSettle) {
      const editedGoFiles = collectEditedGoFilesSinceLastUser(branch, ctx.cwd);
      if (editedGoFiles.length > 0) {
        goLintCheckedOnSettle = true;
        const result = await runHook(
          "go-lint.sh",
          {
            hook_event_name: "Stop",
            edited_files: editedGoFiles,
          },
          600_000,
          ctx.signal,
        );

        const reason = parseJsonBlockReason(result.stdout);
        if (reason) {
          return {
            entries: [
              ...event.entries,
              {
                type: "custom_message",
                customType: "harness-go-lint",
                content: reason,
                display: false,
              },
            ],
            continue: true,
          };
        }
      }
    }

    if (dashRetryCount < MAX_DASH_RETRIES) {
      const lastAssistantText = extractLastAssistantText(branch);
      if (lastAssistantText.length > 0) {
        const result = await runHook(
          "reply-dashes-check.py",
          { last_assistant_message: lastAssistantText },
          10_000,
          ctx.signal,
        );

        const reason = parseJsonBlockReason(result.stdout);
        if (reason) {
          dashRetryCount += 1;
          return {
            entries: [
              ...event.entries,
              {
                type: "custom_message",
                customType: "harness-reply-dashes",
                content: reason,
                display: false,
              },
            ],
            continue: true,
          };
        }
      }
    }
  });
}
