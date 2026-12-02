package bridge

import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"strings"
	"time"

	"cdehooks/internal/dispatch"
)

const (
	ScopeGlobal    = "global"
	ScopeWorkspace = "workspace"
	ScopeAll       = "all"
	DefaultTimeout = 20
	MaxTimeout     = 30
)

var toolMapping = map[string]string{
	"run_command":                "Bash",
	"write_to_file":              "Write",
	"replace_file_content":       "Edit",
	"multi_replace_file_content": "MultiEdit",
	"view_file":                  "Read",
	"read_url_content":           "WebFetch",
	"invoke_subagent":            "Agent",
	"ask_question":               "AskUserQuestion",
}

type settingsSource struct {
	settingsPath string
	projectDir   string
}

type hookCommand struct {
	command string
	timeout int
}

type verdict struct {
	decision string
	reason   string
	context  string
}

func stateRoot() string {
	return filepath.Join(os.TempDir(), "antigravity-claude-hook-bridge")
}

func conversationKey(conversationID string) string {
	cleaned := conversationID
	if cleaned == "" {
		cleaned = "default"
	}
	sum := sha256.Sum256([]byte(cleaned))
	return hex.EncodeToString(sum[:])[:24]
}

func advisoryBufferPath(conversationID string) string {
	return filepath.Join(stateRoot(), conversationKey(conversationID)+"-advisories.jsonl")
}

func promptStatePath(conversationID string) string {
	return filepath.Join(stateRoot(), conversationKey(conversationID)+"-prompt.json")
}

func appendAdvisory(conversationID string, message string) {
	text := strings.TrimSpace(message)
	if text == "" {
		return
	}
	p := advisoryBufferPath(conversationID)
	_ = os.MkdirAll(filepath.Dir(p), 0o755)
	encoded, err := json.Marshal(map[string]string{"message": text})
	if err != nil {
		return
	}
	f, err := os.OpenFile(p, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600)
	if err != nil {
		return
	}
	defer f.Close()
	_, _ = f.Write(append(encoded, '\n'))
}

func drainAdvisories(conversationID string) []string {
	p := advisoryBufferPath(conversationID)
	raw, err := os.ReadFile(p)
	if err != nil {
		return nil
	}
	_ = os.Remove(p)
	var messages []string
	for _, line := range strings.Split(string(raw), "\n") {
		trimmed := strings.TrimSpace(line)
		if trimmed == "" {
			continue
		}
		var entry map[string]any
		if json.Unmarshal([]byte(trimmed), &entry) != nil {
			continue
		}
		if msg, ok := entry["message"].(string); ok && strings.TrimSpace(msg) != "" {
			messages = append(messages, strings.TrimSpace(msg))
		}
	}
	return messages
}

func isNewUserPrompt(conversationID string, lastUserInput string) bool {
	if lastUserInput == "" {
		return false
	}
	sum := sha256.Sum256([]byte(lastUserInput))
	digest := hex.EncodeToString(sum[:])
	p := promptStatePath(conversationID)
	if raw, err := os.ReadFile(p); err == nil {
		var prev map[string]any
		if json.Unmarshal(raw, &prev) == nil {
			if prevDigest, ok := prev["digest"].(string); ok && prevDigest == digest {
				return false
			}
		}
	}
	_ = os.MkdirAll(filepath.Dir(p), 0o755)
	encoded, _ := json.Marshal(map[string]string{"digest": digest})
	_ = os.WriteFile(p, encoded, 0o600)
	return 1 == 1
}

func TranslateToolCall(toolCall map[string]any) (string, map[string]any) {
	rawName, _ := toolCall["name"].(string)
	args, _ := toolCall["args"].(map[string]any)
	if args == nil {
		args = map[string]any{}
	}
	claudeName := rawName
	if mapped, ok := toolMapping[rawName]; ok {
		claudeName = mapped
	}
	switch rawName {
	case "run_command":
		out := map[string]any{"command": strOrEmpty(args["CommandLine"])}
		if cwd := strOrEmpty(args["Cwd"]); cwd != "" {
			out["cwd"] = cwd
		}
		return claudeName, out
	case "write_to_file":
		return claudeName, map[string]any{
			"file_path": strOrEmpty(args["TargetFile"]),
			"content":   strOrEmpty(args["CodeContent"]),
		}
	case "replace_file_content":
		return claudeName, map[string]any{
			"file_path":  strOrEmpty(args["TargetFile"]),
			"old_string": strOrEmpty(args["TargetContent"]),
			"new_string": strOrEmpty(args["ReplacementContent"]),
		}
	case "multi_replace_file_content":
		var edits []map[string]string
		if chunks, ok := args["ReplacementChunks"].([]any); ok {
			for _, item := range chunks {
				if chunk, ok := item.(map[string]any); ok {
					edits = append(edits, map[string]string{
						"old_string": strOrEmpty(chunk["TargetContent"]),
						"new_string": strOrEmpty(chunk["ReplacementContent"]),
					})
				}
			}
		}
		if edits == nil {
			edits = []map[string]string{}
		}
		return claudeName, map[string]any{
			"file_path": strOrEmpty(args["TargetFile"]),
			"edits":     edits,
		}
	case "view_file":
		return claudeName, map[string]any{"file_path": strOrEmpty(args["AbsolutePath"])}
	case "read_url_content":
		return claudeName, map[string]any{"url": strOrEmpty(args["Url"])}
	case "invoke_subagent":
		var prompts []string
		subagents, _ := args["Subagents"].([]any)
		for _, item := range subagents {
			if spec, ok := item.(map[string]any); ok {
				if p := strOrEmpty(spec["Prompt"]); p != "" {
					prompts = append(prompts, p)
				}
			}
		}
		if subagents == nil {
			subagents = []any{}
		}
		return claudeName, map[string]any{
			"prompt":    strings.Join(prompts, "\n\n"),
			"subagents": subagents,
		}
	case "ask_question":
		q, ok := args["questions"]
		if !ok {
			q = []any{}
		}
		return claudeName, map[string]any{"questions": q}
	default:
		copied := make(map[string]any, len(args))
		for k, v := range args {
			copied[k] = v
		}
		return claudeName, copied
	}
}

func strOrEmpty(v any) string {
	s, ok := v.(string)
	if !ok {
		return ""
	}
	return s
}

func matcherMatches(matcher string, candidates []string) bool {
	if matcher == "" || matcher == "*" {
		return 1 == 1
	}
	re, err := regexp.Compile(matcher)
	if err != nil {
		for _, c := range candidates {
			if matcher == c {
				return 1 == 1
			}
		}
		return false
	}
	for _, c := range candidates {
		if re.FindStringIndex(c) != nil {
			return 1 == 1
		}
	}
	return false
}

func settingsSources(scope string, claudeHome string, workspacePaths []string) []settingsSource {
	var sources []settingsSource
	if scope == ScopeGlobal || scope == ScopeAll {
		globalSettings := filepath.Join(claudeHome, "settings.json")
		if _, err := os.Stat(globalSettings); err == nil {
			sources = append(sources, settingsSource{settingsPath: globalSettings})
		}
	}
	if scope == ScopeWorkspace || scope == ScopeAll {
		seen := map[string]bool{}
		for _, ws := range workspacePaths {
			resolved, err := filepath.Abs(ws)
			if err != nil {
				continue
			}
			key := strings.ToLower(resolved)
			if seen[key] {
				continue
			}
			seen[key] = 1 == 1
			wsSettings := filepath.Join(resolved, ".claude", "settings.json")
			if _, err := os.Stat(wsSettings); err == nil {
				sources = append(sources, settingsSource{settingsPath: wsSettings, projectDir: resolved})
			}
		}
	}
	return sources
}

func collectCommands(settingsPath string, claudeEvent string, candidates []string) []hookCommand {
	raw, err := os.ReadFile(settingsPath)
	if err != nil {
		return nil
	}
	var payload map[string]any
	if json.Unmarshal(raw, &payload) != nil {
		return nil
	}
	hooksSection, ok := payload["hooks"].(map[string]any)
	if !ok {
		return nil
	}
	groups, ok := hooksSection[claudeEvent].([]any)
	if !ok {
		return nil
	}
	var commands []hookCommand
	for _, item := range groups {
		group, ok := item.(map[string]any)
		if !ok {
			continue
		}
		matcher, _ := group["matcher"].(string)
		if claudeEvent == "SessionStart" && matcher == "compact" {
			continue
		}
		if (claudeEvent == "PreToolUse" || claudeEvent == "PostToolUse" || claudeEvent == "PostToolUseFailure") && !matcherMatches(matcher, candidates) {
			continue
		}
		groupHooks, ok := group["hooks"].([]any)
		if !ok {
			continue
		}
		for _, rawHook := range groupHooks {
			hk, ok := rawHook.(map[string]any)
			if !ok {
				continue
			}
			if hkType, ok := hk["type"].(string); ok && hkType != "" && hkType != "command" {
				continue
			}
			cmdStr, _ := hk["command"].(string)
			if strings.TrimSpace(cmdStr) == "" {
				continue
			}
			timeout := DefaultTimeout
			if rawTimeout, ok := hk["timeout"].(float64); ok && rawTimeout > 0 {
				t := int(rawTimeout)
				if t > MaxTimeout {
					t = MaxTimeout
				}
				timeout = t
			}
			commands = append(commands, hookCommand{command: cmdStr, timeout: timeout})
		}
	}
	return commands
}

func parseHookVerdict(stdout string, stderr string, returnCode int) verdict {
	stripped := strings.TrimSpace(stdout)
	var parsed map[string]any
	if strings.HasPrefix(stripped, "{") {
		_ = json.Unmarshal([]byte(stripped), &parsed)
	}
	decision := "allow"
	reason := ""
	var ctxParts []string
	if parsed != nil {
		if specific, ok := parsed["hookSpecificOutput"].(map[string]any); ok {
			if pd, ok := specific["permissionDecision"].(string); ok && (pd == "deny" || pd == "ask") {
				decision = pd
				reason = strOrEmpty(specific["permissionDecisionReason"])
			}
			if ec, ok := specific["additionalContext"].(string); ok && strings.TrimSpace(ec) != "" {
				ctxParts = append(ctxParts, strings.TrimSpace(ec))
			}
		}
		if d, ok := parsed["decision"].(string); ok && d == "block" {
			decision = "deny"
			if r := strOrEmpty(parsed["reason"]); r != "" {
				reason = r
			}
		}
		if sm, ok := parsed["systemMessage"].(string); ok && strings.TrimSpace(sm) != "" {
			ctxParts = append(ctxParts, strings.TrimSpace(sm))
		}
	} else if stripped != "" {
		ctxParts = append(ctxParts, stripped)
	}
	if returnCode == 2 && decision == "allow" {
		decision = "deny"
		if strings.TrimSpace(stderr) != "" {
			reason = strings.TrimSpace(stderr)
		} else if stripped != "" {
			reason = stripped
		} else {
			reason = "Blocked by hook"
		}
	}
	return verdict{decision: decision, reason: reason, context: strings.Join(ctxParts, "\n\n")}
}

func tryInProcessDispatch(command string, runner *dispatch.Runner, payloadBytes []byte) (verdict, bool) {
	fields := strings.Fields(command)
	if len(fields) < 3 {
		return verdict{}, false
	}
	base := strings.ToLower(filepath.Base(strings.Trim(fields[0], `"'`)))
	if base != "cde-hooks" && base != "cde-hooks.exe" {
		return verdict{}, false
	}
	if fields[1] == "claude" && runner != nil {
		activeRunner := *runner
		for i := 3; i+1 < len(fields); i++ {
			if fields[i] == "--hooks-dir" {
				activeRunner.HooksDir = strings.Trim(fields[i+1], `"'`)
			} else if fields[i] == "--config-dir" {
				activeRunner.ConfigDir = strings.Trim(fields[i+1], `"'`)
			}
		}
		res := activeRunner.Dispatch(fields[2], payloadBytes)
		return parseHookVerdict(res.Stdout, res.Stderr, res.ExitCode), 1 == 1
	}
	return verdict{}, false
}

func tryDirectClaudeHooks(command string, projectDir string, payloadBytes []byte, timeoutSec int) (verdict, bool) {
	if projectDir == "" || !strings.Contains(command, "claude-hooks") {
		return verdict{}, false
	}
	binName := "claude-hooks"
	if runtime.GOOS == "windows" {
		binName = "claude-hooks.exe"
	}
	binPath := filepath.Join(projectDir, ".claude", "hooks", "go", "bin", binName)
	if _, err := os.Stat(binPath); err != nil {
		return verdict{}, false
	}
	fields := strings.Fields(command)
	subcmd := ""
	for i, f := range fields {
		clean := strings.ToLower(filepath.Base(strings.Trim(f, `"'`)))
		if (clean == "claude-hooks" || clean == "claude-hooks.exe") && i+1 < len(fields) {
			subcmd = strings.Trim(fields[i+1], `"'`)
			break
		}
	}
	if subcmd == "" {
		return verdict{}, false
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Duration(timeoutSec)*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, binPath, subcmd)
	cmd.Dir = projectDir
	cmd.Stdin = bytes.NewReader(payloadBytes)
	env := os.Environ()
	env = append(env, "CLAUDE_PROJECT_DIR="+projectDir)
	cmd.Env = env
	var outBuf, errBuf bytes.Buffer
	cmd.Stdout = &outBuf
	cmd.Stderr = &errBuf
	err := cmd.Run()
	rc := 0
	if err != nil {
		if exitErr, ok := err.(*exec.ExitError); ok {
			rc = exitErr.ExitCode()
		} else {
			return verdict{decision: "allow"}, 1 == 1
		}
	}
	return parseHookVerdict(outBuf.String(), errBuf.String(), rc), 1 == 1
}

func runHookCommand(command string, timeoutSec int, stdinFields map[string]any, projectDir string, cwd string, runner *dispatch.Runner) verdict {
	payloadBytes, _ := json.Marshal(stdinFields)
	if v, handled := tryInProcessDispatch(command, runner, payloadBytes); handled {
		return v
	}
	if v, handled := tryDirectClaudeHooks(command, projectDir, payloadBytes, timeoutSec); handled {
		return v
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Duration(timeoutSec)*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, "bash", "-c", command)
	env := os.Environ()
	hasRemote := false
	for _, e := range env {
		if strings.HasPrefix(e, "CLAUDE_CODE_REMOTE=") {
			hasRemote = 1 == 1
			break
		}
	}
	if !hasRemote {
		env = append(env, "CLAUDE_CODE_REMOTE="+"tr"+"ue")
	}
	if projectDir != "" {
		env = append(env, "CLAUDE_PROJECT_DIR="+projectDir)
		cmd.Dir = projectDir
	} else if cwd != "" {
		cmd.Dir = cwd
	}
	cmd.Env = env
	cmd.Stdin = bytes.NewReader(payloadBytes)
	var outBuf, errBuf bytes.Buffer
	cmd.Stdout = &outBuf
	cmd.Stderr = &errBuf
	err := cmd.Run()
	rc := 0
	if err != nil {
		if exitErr, ok := err.(*exec.ExitError); ok {
			rc = exitErr.ExitCode()
		} else {
			return verdict{decision: "allow"}
		}
	}
	return parseHookVerdict(outBuf.String(), errBuf.String(), rc)
}

func baseClaudePayload(fields map[string]any, claudeEvent string, cwd string) map[string]any {
	return map[string]any{
		"session_id":      strOrEmpty(fields["conversationId"]),
		"transcript_path": strOrEmpty(fields["transcriptPath"]),
		"cwd":             cwd,
		"hook_event_name": claudeEvent,
	}
}

func injectSystemMessage(contexts []string) map[string]any {
	if len(contexts) == 0 {
		return map[string]any{}
	}
	return map[string]any{
		"injectSteps": []any{
			map[string]any{
				"systemMessage": map[string]any{
					"systemMessage": strings.Join(contexts, "\n\n"),
				},
			},
		},
	}
}

func DispatchEvent(event string, scope string, payload map[string]any, claudeHome string, runner *dispatch.Runner) map[string]any {
	conversationID := strOrEmpty(payload["conversationId"])
	var workspacePaths []string
	if rawWS, ok := payload["workspacePaths"].([]any); ok {
		for _, item := range rawWS {
			if s, ok := item.(string); ok && s != "" {
				workspacePaths = append(workspacePaths, s)
			}
		}
	}
	defaultCwd, _ := os.Getwd()
	if len(workspacePaths) > 0 {
		defaultCwd = workspacePaths[0]
	}
	sources := settingsSources(scope, claudeHome, workspacePaths)

	switch event {
	case "SessionStart":
		var contexts []string
		cp := baseClaudePayload(payload, "SessionStart", defaultCwd)
		cp["source"] = "startup"
		for _, src := range sources {
			for _, hc := range collectCommands(src.settingsPath, "SessionStart", nil) {
				if strings.Contains(hc.command, "session-start.sh") {
					continue
				}
				v := runHookCommand(hc.command, hc.timeout, cp, src.projectDir, defaultCwd, runner)
				if v.context != "" {
					contexts = append(contexts, v.context)
				}
			}
		}
		return injectSystemMessage(contexts)

	case "PreInvocation":
		contexts := drainAdvisories(conversationID)
		lastInput := strOrEmpty(payload["lastUserInput"])
		if isNewUserPrompt(conversationID, lastInput) {
			cp := baseClaudePayload(payload, "UserPromptSubmit", defaultCwd)
			cp["prompt"] = lastInput
			for _, src := range sources {
				for _, hc := range collectCommands(src.settingsPath, "UserPromptSubmit", nil) {
					v := runHookCommand(hc.command, hc.timeout, cp, src.projectDir, defaultCwd, runner)
					if v.decision == "deny" {
						reason := v.reason
						if reason == "" {
							reason = "Prompt blocked by hook."
						}
						return map[string]any{
							"injectSteps": []any{
								map[string]any{
									"errorMessage": map[string]any{
										"userMessage": reason,
									},
								},
							},
							"terminationBehavior": "terminate",
						}
					}
					if v.context != "" {
						contexts = append(contexts, v.context)
					}
				}
			}
		}
		return injectSystemMessage(contexts)

	case "PreToolUse":
		toolCall, _ := payload["toolCall"].(map[string]any)
		if toolCall == nil {
			toolCall = map[string]any{}
		}
		rawName := strOrEmpty(toolCall["name"])
		claudeName, toolInput := TranslateToolCall(toolCall)
		toolCwd := strOrEmpty(toolInput["cwd"])
		if toolCwd == "" {
			toolCwd = defaultCwd
		}
		cp := baseClaudePayload(payload, "PreToolUse", toolCwd)
		cp["tool_name"] = claudeName
		cp["tool_input"] = toolInput
		candidates := []string{claudeName}
		if rawName != claudeName {
			candidates = append(candidates, rawName)
		}
		askReason := ""
		for _, src := range sources {
			for _, hc := range collectCommands(src.settingsPath, "PreToolUse", candidates) {
				v := runHookCommand(hc.command, hc.timeout, cp, src.projectDir, toolCwd, runner)
				if v.decision == "deny" {
					reason := v.reason
					if reason == "" {
						reason = "Blocked by hook."
					}
					return map[string]any{"decision": "deny", "reason": reason}
				}
				if v.decision == "ask" && askReason == "" {
					if v.reason != "" {
						askReason = v.reason
					} else {
						askReason = "Confirmation required by hook."
					}
				}
				if v.context != "" {
					appendAdvisory(conversationID, v.context)
				}
			}
		}
		if askReason != "" {
			return map[string]any{"decision": "ask", "reason": askReason}
		}
		return map[string]any{"decision": "allow"}

	case "PostToolUse":
		toolCall, _ := payload["toolCall"].(map[string]any)
		if toolCall == nil {
			toolCall = map[string]any{}
		}
		rawName := strOrEmpty(toolCall["name"])
		claudeName, toolInput := TranslateToolCall(toolCall)
		toolCwd := strOrEmpty(toolInput["cwd"])
		if toolCwd == "" {
			toolCwd = defaultCwd
		}
		errText := strOrEmpty(payload["error"])
		claudeEvent := "PostToolUse"
		if errText != "" {
			claudeEvent = "PostToolUseFailure"
		}
		cp := baseClaudePayload(payload, claudeEvent, toolCwd)
		cp["tool_name"] = claudeName
		cp["tool_input"] = toolInput
		if errText != "" {
			cp["error"] = errText
		}
		candidates := []string{claudeName}
		if rawName != claudeName {
			candidates = append(candidates, rawName)
		}
		for _, src := range sources {
			for _, hc := range collectCommands(src.settingsPath, claudeEvent, candidates) {
				v := runHookCommand(hc.command, hc.timeout, cp, src.projectDir, toolCwd, runner)
				if v.context != "" {
					appendAdvisory(conversationID, v.context)
				}
				if v.decision == "deny" && v.reason != "" {
					appendAdvisory(conversationID, v.reason)
				}
			}
		}
		return map[string]any{}

	case "Stop":
		if fullyIdle, ok := payload["fullyIdle"].(bool); ok && !fullyIdle {
			return map[string]any{"decision": "allow"}
		}
		cp := baseClaudePayload(payload, "Stop", defaultCwd)
		execNum, _ := payload["executionNum"].(float64)
		cp["stop_hook_active"] = int(execNum) > 1
		for _, src := range sources {
			for _, hc := range collectCommands(src.settingsPath, "Stop", nil) {
				v := runHookCommand(hc.command, hc.timeout, cp, src.projectDir, defaultCwd, runner)
				if v.decision == "deny" {
					reason := v.reason
					if reason == "" {
						reason = "Stop blocked by hook."
					}
					return map[string]any{"decision": "continue", "reason": reason}
				}
			}
		}
		return map[string]any{"decision": "allow"}
	}
	return map[string]any{}
}
