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

	"cdehooks/internal/daemon"
	"cdehooks/internal/ghbroker"
)

const (
	ScopeGlobal    = "global"
	ScopeWorkspace = "workspace"
	ScopeAll       = "all"
	DefaultTimeout = 30
	MaxTimeout     = 60
)

func SupportedEvent(event string) bool {
	switch event {
	case "SessionStart", "PreInvocation", "PreToolUse", "PostToolUse", "PostInvocation", "Stop":
		return 1 == 1
	default:
		return false
	}
}

func SupportedScope(scope string) bool {
	return scope == ScopeGlobal || scope == ScopeWorkspace || scope == ScopeAll
}

var toolMapping = map[string]string{
	"run_command":                "Bash",
	"write_to_file":              "Write",
	"replace_file_content":       "Edit",
	"multi_replace_file_content": "MultiEdit",
	"view_file":                  "Read",
	"read_url_content":           "WebFetch",
	"invoke_subagent":            "Agent",
	"ask_question":               "AskUserQuestion",
	"grep_search":                "Grep",
	"find_by_name":               "Glob",
	"list_dir":                   "Glob",
}

const githubServerName = "github"

const eagerGitHubServer = `(?i)^mcp_(?:[^_].*?)?github.*?_(`

var eagerGitHubTools = []*regexp.Regexp{
	regexp.MustCompile(eagerGitHubServer + `actions_run_trigger|add_issue_comment|add_reply_to_pull_request_comment|create_or_update_file|create_pull_request|create_pull_request_with_copilot|delete_file|enable_pr_auto_merge|enable_pull_request_auto_merge|issue_write|merge_pull_request|pull_request_review_write|push_files|resolve_review_thread|sub_issue_write|subscribe_pr_activity|update_issue_comment|update_pull_request)$`),
	regexp.MustCompile(eagerGitHubServer + `(?:actions|add|assign|create|custom_properties|delete|disable|discussion_comment|dismiss|enable|find|fork|get|github_support|hide|issue|label|list|manage|mark|merge|projects|pull_request|push|remove|repository|reprioritize|request|resolve|run|search|set|star|sub_issue|submit|ui|unhide|unresolve|unstar|update)_.+)$`),
}

type settingsSource struct {
	settingsPath  string
	projectDir    string
	preToolGroups []any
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
	return filepath.Join(os.TempDir(), "antigravity-hook-bridge")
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

func translateMCPCall(rawName string, args map[string]any) (string, map[string]any, bool) {
	if rawName == "call_mcp_tool" {
		server, tool := strOrEmpty(args["ServerName"]), strOrEmpty(args["ToolName"])
		if server == "" || tool == "" {
			return "", nil, false
		}
		if strings.Contains(strings.ToLower(server), githubServerName) {
			server = githubServerName
		}
		input, _ := args["Arguments"].(map[string]any)
		if text, ok := args["Arguments"].(string); ok {
			_ = json.Unmarshal([]byte(text), &input)
		}
		if input == nil {
			input = map[string]any{}
		}
		return "mcp__" + server + "__" + tool, input, 1 == 1
	}
	for _, pattern := range eagerGitHubTools {
		if match := pattern.FindStringSubmatch(rawName); match != nil {
			return "mcp__" + githubServerName + "__" + match[1], args, 1 == 1
		}
	}
	return "", nil, false
}

func TranslateToolCall(toolCall map[string]any) (string, map[string]any) {
	rawName, _ := toolCall["name"].(string)
	args, _ := toolCall["args"].(map[string]any)
	if args == nil {
		args = map[string]any{}
	}
	if name, input, ok := translateMCPCall(rawName, args); ok {
		return name, input
	}
	claudeName := rawName
	if mapped, ok := toolMapping[rawName]; ok {
		claudeName = mapped
	}
	switch rawName {
	case "run_command":
		out := map[string]any{"command": firstString(args, "CommandLine", "command")}
		if cwd := firstString(args, "Cwd", "cwd"); cwd != "" {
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
		return claudeName, map[string]any{"file_path": firstString(args, "AbsolutePath", "file_path")}
	case "read_url_content":
		return claudeName, map[string]any{"url": strOrEmpty(args["Url"])}
	case "invoke_subagent":
		subagents, hasSubagents := args["Subagents"].([]any)
		if !hasSubagents {
			translated := map[string]any{
				"prompt":      strOrEmpty(args["Prompt"]),
				"description": strOrEmpty(args["Role"]),
			}
			if rawType := strOrEmpty(args["TypeName"]); rawType != "" {
				translated["subagent_type"] = rawType
			}
			if rawModel := strOrEmpty(args["Model"]); rawModel != "" {
				translated["model"] = rawModel
			}
			return claudeName, translated
		}
		var prompts []string
		for _, item := range subagents {
			if spec, ok := item.(map[string]any); ok {
				if p := strOrEmpty(spec["Prompt"]); p != "" {
					prompts = append(prompts, p)
				}
			}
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

func firstString(fields map[string]any, keys ...string) string {
	for _, key := range keys {
		if value := strOrEmpty(fields[key]); value != "" {
			return value
		}
	}
	return ""
}

func normalizeWindowsDrive(pathValue string) string {
	if runtime.GOOS == "windows" && len(pathValue) >= 2 && pathValue[1] == ':' && pathValue[0] >= 'a' && pathValue[0] <= 'z' {
		return strings.ToUpper(pathValue[:1]) + pathValue[1:]
	}
	return pathValue
}

func workspaceDirs(payload map[string]any) []string {
	raw, _ := payload["workspacePaths"].([]any)
	var dirs []string
	for _, item := range raw {
		if s, ok := item.(string); ok && s != "" {
			dirs = append(dirs, normalizeWindowsDrive(s))
		}
	}
	return dirs
}

func hasWorkspaceSettings(dirs []string) bool {
	for _, dir := range dirs {
		if _, err := os.Stat(filepath.Join(dir, ".claude", "settings.json")); err == nil {
			return true
		}
	}
	return false
}

func HasWorkspaceSettings(payload map[string]any) bool {
	return hasWorkspaceSettings(workspaceDirs(payload))
}

func toolDirectory(claudeName string, toolInput map[string]any, defaultCwd string) string {
	if cwd := strOrEmpty(toolInput["cwd"]); cwd != "" && !strings.HasPrefix(claudeName, "mcp__") {
		return normalizeWindowsDrive(cwd)
	}
	return normalizeWindowsDrive(defaultCwd)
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

func readHookGroups(settingsPath string, claudeEvent string) ([]any, bool) {
	raw, err := os.ReadFile(settingsPath)
	if err != nil {
		return nil, false
	}
	var payload map[string]any
	if json.Unmarshal(raw, &payload) != nil {
		return nil, false
	}
	hooksSection, ok := payload["hooks"].(map[string]any)
	if !ok {
		return nil, false
	}
	groups, ok := hooksSection[claudeEvent].([]any)
	return groups, ok
}

func collectCommands(settingsPath string, claudeEvent string, candidates []string) []hookCommand {
	groups, _ := readHookGroups(settingsPath, claudeEvent)
	return collectHookCommands(groups, claudeEvent, candidates)
}

func collectHookCommands(groups []any, claudeEvent string, candidates []string) []hookCommand {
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
			if hookType, exists := hk["type"]; exists && hookType != "command" {
				continue
			}
			cmdStr, _ := hk["command"].(string)
			if strings.TrimSpace(cmdStr) == "" {
				continue
			}
			timeout := DefaultTimeout
			switch rawTimeout := hk["timeout"].(type) {
			case float64:
				if rawTimeout > 0 {
					timeout = int(min(rawTimeout, MaxTimeout))
				}
			case bool:
				if rawTimeout {
					timeout = 1
				}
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

func runHookCommand(command string, timeoutSec int, stdinFields map[string]any, projectDir string, cwd string) verdict {
	return runHookCommandWithProxy(command, timeoutSec, stdinFields, projectDir, cwd, "", "")
}

type DaemonHookFunc func(claudeEvent string, payload []byte, cwd string) (int, string, string)

var reDaemonCallCommand = regexp.MustCompile(`(?:^|[\\/])cde-hooks(?:\.exe)?["']?\s+(?:call\s+)?claude\s+[A-Za-z]+`)

func isDaemonHookCommand(command string) bool {
	return reDaemonCallCommand.MatchString(strings.TrimSpace(command))
}

var (
	windowsDirectExePattern = regexp.MustCompile(`(?i)^(?:[A-Za-z]:[/\\][-\w./\\]+\.exe|"[A-Za-z]:[/\\][-\w ./\\]+\.exe")(?:[ \t]+(?:[-\w./:=]+|"[-\w ./\\:=]*[^"\\$\x60\r\n]"))*$`)
	windowsArgTokenPattern  = regexp.MustCompile(`"([^"]*)"|(\S+)`)
)

func runHookCommandWithProxy(command string, timeoutSec int, stdinFields map[string]any, projectDir string, cwd string, ghProxyAddr string, ghProxyToken string) verdict {
	return runHookCommandWithRunner(command, timeoutSec, stdinFields, projectDir, cwd, ghProxyAddr, ghProxyToken, nil)
}

func runHookCommandWithRunner(command string, timeoutSec int, stdinFields map[string]any, projectDir string, cwd string, ghProxyAddr string, ghProxyToken string, daemonFn DaemonHookFunc) verdict {
	if isDaemonHookCommand(command) {
		if daemonFn == nil {
			return verdict{decision: "allow"}
		}
		effectiveCwd := cwd
		if projectDir != "" {
			effectiveCwd = projectDir
		}
		claudeEvent, _ := stdinFields["hook_event_name"].(string)
		payloadBytes, _ := json.Marshal(stdinFields)
		code, stdout, stderr := daemonFn(claudeEvent, payloadBytes, effectiveCwd)
		return parseHookVerdict(stdout, stderr, code)
	}
	payloadBytes, _ := json.Marshal(stdinFields)
	timeout := time.Duration(timeoutSec) * time.Second
	ctx, cancel := context.WithTimeout(context.Background(), timeout)
	defer cancel()
	var cmd *exec.Cmd
	if runtime.GOOS == "windows" && windowsDirectExePattern.MatchString(command) {
		matches := windowsArgTokenPattern.FindAllStringSubmatch(command, -1)
		argv := make([]string, len(matches))
		for i, m := range matches {
			argv[i] = m[1] + m[2]
		}
		cmd = exec.CommandContext(ctx, argv[0], argv[1:]...)
	} else {
		cmd = exec.CommandContext(ctx, "bash", "-c", command)
	}
	daemon.HideSubprocessWindow(cmd)
	if projectDir != "" {
		cmd.Dir = projectDir
	} else if cwd != "" {
		cmd.Dir = cwd
	}
	env := os.Environ()
	if ghProxyAddr != "" {
		env = ghbroker.SanitizedEnv(env, ghProxyAddr, ghProxyToken)
	}
	if projectDir != "" {
		env = append(env, "CLAUDE_PROJECT_DIR="+projectDir)
	}
	env = append(env, "ANTIGRAVITY_HOOK_BRIDGE=1")
	cmd.Env = env
	cmd.Stdin = bytes.NewReader(payloadBytes)
	cmd.WaitDelay = timeout
	var outBuf, errBuf bytes.Buffer
	cmd.Stdout = &outBuf
	cmd.Stderr = &errBuf
	finished := make(chan error, 1)
	go func() { finished <- cmd.Run() }()
	select {
	case <-ctx.Done():
		return verdict{decision: "allow"}
	case err := <-finished:
		if ctx.Err() != nil {
			return verdict{decision: "allow"}
		}
		if err == nil {
			return parseHookVerdict(outBuf.String(), errBuf.String(), 0)
		}
		if exitErr, ok := err.(*exec.ExitError); ok {
			return parseHookVerdict(outBuf.String(), errBuf.String(), exitErr.ExitCode())
		}
		return verdict{decision: "allow"}
	}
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

func DispatchEvent(event string, scope string, payload map[string]any, claudeHome string) map[string]any {
	return DispatchEventWithProxy(event, scope, payload, claudeHome, "", "")
}

func DispatchEventWithProxy(event string, scope string, payload map[string]any, claudeHome string, ghProxyAddr string, ghProxyToken string) map[string]any {
	return DispatchEventWithRunner(event, scope, payload, claudeHome, ghProxyAddr, ghProxyToken, nil)
}

func DispatchEventWithRunner(event string, scope string, payload map[string]any, claudeHome string, ghProxyAddr string, ghProxyToken string, daemonFn DaemonHookFunc) map[string]any {
	conversationID := strOrEmpty(payload["conversationId"])
	workspacePaths := workspaceDirs(payload)
	defaultCwd, _ := os.Getwd()
	if len(workspacePaths) > 0 {
		defaultCwd = workspacePaths[0]
	} else {
		defaultCwd = normalizeWindowsDrive(defaultCwd)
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
				v := runHookCommandWithRunner(hc.command, hc.timeout, cp, src.projectDir, defaultCwd, ghProxyAddr, ghProxyToken, daemonFn)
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
					v := runHookCommandWithRunner(hc.command, hc.timeout, cp, src.projectDir, defaultCwd, ghProxyAddr, ghProxyToken, daemonFn)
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
		return dispatchPreToolUse(payload, conversationID, defaultCwd, sources, ghProxyAddr, ghProxyToken, daemonFn)

	case "PostToolUse":
		toolCall, _ := payload["toolCall"].(map[string]any)
		if toolCall == nil {
			toolCall = map[string]any{}
		}
		rawName := strOrEmpty(toolCall["name"])
		claudeName, toolInput := TranslateToolCall(toolCall)
		toolCwd := toolDirectory(claudeName, toolInput, defaultCwd)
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
				v := runHookCommandWithRunner(hc.command, hc.timeout, cp, src.projectDir, toolCwd, ghProxyAddr, ghProxyToken, daemonFn)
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
				v := runHookCommandWithRunner(hc.command, hc.timeout, cp, src.projectDir, defaultCwd, ghProxyAddr, ghProxyToken, daemonFn)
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

func shouldSkipAntigravityPreToolUseHook(command string) bool {
	normalized := strings.ReplaceAll(command, "\\", "/")
	return strings.Contains(normalized, "agent_quota_throttle_hook.py") ||
		strings.Contains(normalized, "blocking/ask_judge.py")
}

func dispatchPreToolUse(payload map[string]any, conversationID, defaultCwd string, sources []settingsSource, ghProxyAddr string, ghProxyToken string, daemonFn DaemonHookFunc) map[string]any {
	toolCall, _ := payload["toolCall"].(map[string]any)
	if toolCall == nil {
		args, _ := payload["tool_input"].(map[string]any)
		toolCall = map[string]any{"name": strOrEmpty(payload["tool_name"]), "args": args}
	}
	rawName := strOrEmpty(toolCall["name"])
	claudeName, toolInput := TranslateToolCall(toolCall)
	toolCwd := toolDirectory(claudeName, toolInput, defaultCwd)
	cp := baseClaudePayload(payload, "PreToolUse", toolCwd)
	cp["tool_name"] = claudeName
	cp["tool_input"] = toolInput
	candidates := []string{claudeName}
	if rawName != claudeName {
		candidates = append(candidates, rawName)
	}
	askReason := ""
	for _, src := range sources {
		groups := src.preToolGroups
		if src.settingsPath != "" {
			groups, _ = readHookGroups(src.settingsPath, "PreToolUse")
		}
		for _, hc := range collectHookCommands(groups, "PreToolUse", candidates) {
			if shouldSkipAntigravityPreToolUseHook(hc.command) {
				continue
			}
			v := runHookCommandWithRunner(hc.command, hc.timeout, cp, src.projectDir, toolCwd, ghProxyAddr, ghProxyToken, daemonFn)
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
}
