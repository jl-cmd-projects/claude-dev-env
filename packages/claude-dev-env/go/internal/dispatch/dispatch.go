package dispatch

import (
	"bytes"
	"encoding/json"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"

	"cdehooks/internal/daemon"
	"cdehooks/internal/ghbroker"
	"cdehooks/internal/policy"
)

type HookResult struct {
	ExitCode int
	Stdout   string
	Stderr   string
}

type Runner struct {
	HooksDir      string
	ConfigDir     string
	GHProxyAddr   string
	GHProxyToken  string
	Cwd           string
	Env           map[string]string
	PythonExe     string
	Python313     string
	NodeExe       string
	ResolvePython func() string
	ResolvePy313  func() string
	ResolveNode   func() string
	IsCodex       bool
}

var (
	reCreatePR          = regexp.MustCompile(`^mcp__.*__create_pull_request$`)
	rePRLifecycle       = regexp.MustCompile(`^mcp__.*__(create_pull_request|actions_run_trigger)$`)
	reResolveThread     = regexp.MustCompile(`^(mcp__.*__resolve_review_thread|mcp__.*__pull_request_review_write)$`)
	reMergeReview       = regexp.MustCompile(`^mcp__.*__(create_pull_request|merge_pull_request|enable_pr_auto_merge)$`)
	reUpdateMessage     = regexp.MustCompile(`^mcp__.*__update_message$`)
	reIssueComment      = regexp.MustCompile(`^mcp__.*__(add_issue_comment|issue_write|update_issue_comment)$`)
	reWakeup            = regexp.MustCompile(`^(ScheduleWakeup|CronCreate|mcp__.*__(send_later|create_trigger|update_trigger))$`)
	reOwnedPRPost       = regexp.MustCompile(`^(exec_command|shell_command|mcp__.*__(create_pull_request|github_create_pull_request))$`)
	reCodexOwnedPRPost  = regexp.MustCompile(`^(Bash|PowerShell|exec_command|shell_command|mcp__.*__(create_pull_request|github_create_pull_request))$`)
	reVerifyBeforeAct   = regexp.MustCompile(`^(Write|Edit|MultiEdit|NotebookEdit|Agent|Task|apply_patch|mcp__.*)$`)
	rePRBabysit         = regexp.MustCompile(`^(Skill|Read|Monitor|mcp__.*__subscribe_pr_activity)$`)
	reAskCardGate       = regexp.MustCompile(`^(AskUserQuestion|mcp__hearthbot__(ask_decision|post_message|reply|request_decision|this_task|update_message)|request_user_input|request_user_input_async)$`)
	reHandoffPacket     = regexp.MustCompile(`^(mcp__hearthbot__(reply|post_message|update_message|start_thread_session|message_thread)|mcp__.*__send_message|SendUserFile)$`)
	rePlainLanguagePost = regexp.MustCompile(`^mcp__hearthbot__(post_message|reply|this_task|update_message|update_status)$`)
)

func (r *Runner) isAntigravityBridge() bool {
	if r != nil && len(r.Env) > 0 {
		return r.Env["ANTIGRAVITY_HOOK_BRIDGE"] == "1"
	}
	return os.Getenv("ANTIGRAVITY_HOOK_BRIDGE") == "1"
}

func isCloudSession() bool {
	return strings.EqualFold(strings.TrimSpace(os.Getenv("CLAUDE_CODE_REMOTE")), "tr"+"ue")
}

func stringField(m map[string]any, key string) string {
	v, ok := m[key].(string)
	if !ok {
		return ""
	}
	return v
}

func mapField(m map[string]any, key string) map[string]any {
	v, ok := m[key].(map[string]any)
	if !ok {
		return nil
	}
	return v
}

func fileExists(path string) bool {
	if path == "" {
		return false
	}
	_, err := os.Stat(path)
	return err == nil
}

func stepNotesEnabled(configDir string) bool {
	homeDir, err := os.UserHomeDir()
	if err == nil && fileExists(filepath.Join(homeDir, ".claude", ".step-notes-on")) {
		return 1 == 1
	}
	return configDir != "" && fileExists(filepath.Join(configDir, ".step-notes-on"))
}

func needsNestedProjectHooks() bool {
	projectDir := strings.TrimSpace(os.Getenv("CLAUDE_PROJECT_DIR"))
	if projectDir == "" {
		return false
	}
	if isCloudSession() {
		return 1 == 1
	}
	if fileExists(filepath.Join(projectDir, ".git")) || fileExists(filepath.Join(projectDir, ".claude", "settings.json")) {
		return false
	}
	return 1 == 1
}

func isContextBudgetCandidate(toolName string, toolInput map[string]any, cwd string) bool {
	if toolName == "apply_patch" {
		return 1 == 1
	}
	rawPath := stringField(toolInput, "file_path")
	if rawPath == "" {
		return false
	}
	norm := strings.ReplaceAll(rawPath, "\\", "/")
	lower := strings.ToLower(norm)
	base := strings.ToLower(filepath.Base(norm))
	if base == "agents.md" || base == "claude.md" || base == "skill.md" || base == "rule.md" || base == "memory.md" || base == "context-budget.json" {
		return 1 == 1
	}
	if strings.Contains(lower, "/rules/") && (strings.HasSuffix(lower, ".md") || strings.HasSuffix(lower, ".mdc")) {
		return 1 == 1
	}
	if strings.HasSuffix(lower, ".md") || strings.HasSuffix(lower, ".mdc") {
		dir := filepath.Dir(filepath.FromSlash(norm))
		if !filepath.IsAbs(dir) && cwd != "" {
			dir = filepath.Join(cwd, dir)
		}
		for i := 0; i < 12; i++ {
			policyPath := filepath.Join(dir, ".claude", "context-budget.json")
			if rawPolicy, err := os.ReadFile(policyPath); err == nil {
				var doc struct {
					Kinds []struct {
						Patterns []string `json:"patterns"`
					} `json:"kinds"`
				}
				if json.Unmarshal(rawPolicy, &doc) == nil && len(doc.Kinds) > 0 {
					for _, kind := range doc.Kinds {
						for _, pat := range kind.Patterns {
							patBase := strings.ToLower(filepath.Base(strings.ReplaceAll(pat, "\\", "/")))
							if patBase == base || patBase == "*.md" || patBase == "*.mdc" || strings.Contains(patBase, "*") && strings.HasSuffix(patBase, filepath.Ext(base)) {
								if !strings.Contains(pat, "/") || strings.Contains(lower, strings.ToLower(strings.TrimPrefix(filepath.Dir(strings.ReplaceAll(pat, "\\", "/")), "**/"))) {
									return 1 == 1
								}
							}
						}
					}
					return false
				}
				return 1 == 1
			}
			if fileExists(filepath.Join(dir, ".git")) {
				break
			}
			parent := filepath.Dir(dir)
			if parent == dir {
				break
			}
			dir = parent
		}
	}
	return false
}

func grepGlobNeedsTranscriptGate(toolInput map[string]any, cwd string) bool {
	for _, key := range []string{"path", "pattern", "glob"} {
		v := strings.ToLower(strings.ReplaceAll(stringField(toolInput, key), "\\", "/"))
		if strings.Contains(v, "projects") || strings.Contains(v, ".claude") || strings.Contains(v, "transcript") {
			return 1 == 1
		}
	}
	lowerCwd := strings.ToLower(strings.ReplaceAll(cwd, "\\", "/"))
	return strings.Contains(lowerCwd, ".claude/projects")
}

func promptStartsWithBackgroundEnvelope(prompt string) bool {
	trimmed := strings.TrimSpace(prompt)
	if trimmed == "" {
		return false
	}
	prefixes := []string{
		"<task-notification",
		"<agent-message",
		"[SYSTEM NOTIFICATION",
	}
	for _, p := range prefixes {
		if strings.HasPrefix(trimmed, p) {
			return 1 == 1
		}
	}
	return false
}

func (r *Runner) scriptPath(scriptRel string) string {
	return filepath.Join(r.HooksDir, filepath.FromSlash(scriptRel))
}

func (r *Runner) scriptCommand(exe string, scriptRel string, extraArgs []string) *exec.Cmd {
	cmd := exec.Command(exe, append([]string{r.scriptPath(scriptRel)}, extraArgs...)...)
	if r.Cwd != "" {
		cmd.Dir = r.Cwd
	}
	baseEnv := os.Environ()
	if len(r.Env) > 0 {
		baseEnv = make([]string, 0, len(r.Env))
		for k, v := range r.Env {
			baseEnv = append(baseEnv, k+"="+v)
		}
	}
	if r.GHProxyAddr != "" {
		cmd.Env = ghbroker.SanitizedEnv(baseEnv, r.GHProxyAddr, r.GHProxyToken)
	} else if len(r.Env) > 0 {
		cmd.Env = baseEnv
	}
	return cmd
}

func (r *Runner) startDetached(call scriptCall, payload []byte) {
	if !fileExists(r.scriptPath(call.rel)) {
		return
	}
	cmd := r.scriptCommand(call.exe, call.rel, call.extra)
	daemon.ConfigureDetachedProcess(cmd)
	stdin, err := cmd.StdinPipe()
	if err != nil || cmd.Start() != nil {
		return
	}
	_, _ = stdin.Write(payload)
	_ = stdin.Close()
	go func() { _ = cmd.Wait() }()
}

func (r *Runner) runBatch(batch []scriptCall, payload []byte, stopMode string) []HookResult {
	rels := []string{stopMode}
	for _, call := range batch {
		rels = append(rels, call.rel)
	}
	res := r.runScript(batch[0].exe, batchHostScript, rels, payload)
	var entries []struct {
		Exit   int    `json:"exit"`
		Stdout string `json:"stdout"`
	}
	if json.Unmarshal([]byte(res.Stdout), &entries) != nil || len(entries) == 0 {
		return nil
	}
	results := make([]HookResult, len(entries))
	for i, entry := range entries {
		results[i] = HookResult{ExitCode: entry.Exit, Stdout: entry.Stdout}
	}
	results[len(results)-1].Stderr = res.Stderr
	return results
}

func (r *Runner) runScript(exe string, scriptRel string, extraArgs []string, payload []byte) HookResult {
	if !fileExists(r.scriptPath(scriptRel)) {
		return HookResult{}
	}
	cmd := r.scriptCommand(exe, scriptRel, extraArgs)
	daemon.HideSubprocessWindow(cmd)
	cmd.Stdin = bytes.NewReader(payload)
	var outBuf, errBuf bytes.Buffer
	cmd.Stdout = &outBuf
	cmd.Stderr = &errBuf
	err := cmd.Run()
	exitCode := 0
	if err != nil {
		if exitErr, ok := err.(*exec.ExitError); ok {
			exitCode = exitErr.ExitCode()
		} else {
			exitCode = 1
		}
	}
	return HookResult{ExitCode: exitCode, Stdout: outBuf.String(), Stderr: errBuf.String()}
}

func parseHookDecision(stdout string) (string, string, string, string, map[string]any, bool) {
	trimmed := strings.TrimSpace(stdout)
	if trimmed == "" || !strings.HasPrefix(trimmed, "{") {
		return "", "", "", "", nil, false
	}
	var obj map[string]any
	if err := json.Unmarshal([]byte(trimmed), &obj); err != nil {
		return "", "", "", "", nil, false
	}
	decision := ""
	reason := ""
	addCtx := ""
	var updatedInput map[string]any
	if specific, ok := obj["hookSpecificOutput"].(map[string]any); ok {
		if d, ok := specific["permissionDecision"].(string); ok {
			decision = d
		}
		if rsn, ok := specific["permissionDecisionReason"].(string); ok {
			reason = rsn
		}
		if ctx, ok := specific["additionalContext"].(string); ok {
			addCtx = ctx
		}
		if ui, ok := specific["updatedInput"].(map[string]any); ok {
			updatedInput = ui
		}
	}
	if d, ok := obj["decision"].(string); ok && d == "block" {
		decision = "block"
		if rsn, ok := obj["reason"].(string); ok && rsn != "" {
			reason = rsn
		}
	}
	sysMsg := stringField(obj, "systemMessage")
	suppress, _ := obj["suppressOutput"].(bool)
	return decision, reason, sysMsg, addCtx, updatedInput, suppress
}

func aggregateResults(event string, results []HookResult) HookResult {
	var nonEmpty []HookResult
	var stderrParts []string
	for _, res := range results {
		if res.Stderr != "" {
			stderrParts = append(stderrParts, res.Stderr)
		}
		if res.ExitCode == 2 {
			return HookResult{ExitCode: 2, Stdout: res.Stdout, Stderr: strings.Join(stderrParts, "")}
		}
		if strings.TrimSpace(res.Stdout) != "" {
			nonEmpty = append(nonEmpty, res)
		}
	}
	combinedStderr := strings.Join(stderrParts, "")
	if len(nonEmpty) == 0 {
		return HookResult{ExitCode: 0, Stdout: "", Stderr: combinedStderr}
	}
	if len(nonEmpty) == 1 {
		return HookResult{ExitCode: nonEmpty[0].ExitCode, Stdout: nonEmpty[0].Stdout, Stderr: combinedStderr}
	}
	winDecision := ""
	var reasons []string
	var sysMsgs []string
	var addCtxs []string
	var updatedInput map[string]any
	suppress := false
	hasStructured := false
	var plainParts []string
	for _, res := range nonEmpty {
		dec, rsn, sm, ctx, ui, sup := parseHookDecision(res.Stdout)
		if dec == "" && rsn == "" && sm == "" && ctx == "" && ui == nil && !sup {
			plainParts = append(plainParts, strings.TrimSpace(res.Stdout))
			continue
		}
		hasStructured = 1 == 1
		if dec == "deny" || dec == "block" {
			winDecision = dec
		} else if dec == "ask" && winDecision != "deny" && winDecision != "block" {
			winDecision = "ask"
		} else if dec == "allow" && winDecision == "" {
			winDecision = "allow"
		}
		if rsn != "" {
			reasons = append(reasons, rsn)
		}
		if sm != "" {
			sysMsgs = append(sysMsgs, sm)
		}
		if ctx != "" {
			addCtxs = append(addCtxs, ctx)
		}
		if ui != nil && updatedInput == nil {
			updatedInput = ui
		}
		if sup {
			suppress = 1 == 1
		}
	}
	if !hasStructured {
		return HookResult{ExitCode: 0, Stdout: strings.Join(plainParts, "\n") + "\n", Stderr: combinedStderr}
	}
	out := map[string]any{}
	if winDecision == "block" {
		out["decision"] = "block"
		if len(reasons) > 0 {
			out["reason"] = strings.Join(reasons, " | ")
		}
	} else if winDecision != "" || len(addCtxs) > 0 || updatedInput != nil {
		specific := map[string]any{"hookEventName": event}
		if updatedInput != nil && winDecision == "allow" {
			specific["updatedInput"] = updatedInput
		} else if winDecision != "" {
			specific["permissionDecision"] = winDecision
		}
		if len(reasons) > 0 {
			specific["permissionDecisionReason"] = strings.Join(reasons, " | ")
		}
		if len(addCtxs) > 0 {
			specific["additionalContext"] = strings.Join(addCtxs, "\n")
		}
		out["hookSpecificOutput"] = specific
	}
	if len(sysMsgs) > 0 {
		out["systemMessage"] = strings.Join(sysMsgs, "\n")
	}
	if suppress {
		out["suppressOutput"] = 1 == 1
	}
	encoded, err := json.Marshal(out)
	if err != nil {
		return HookResult{ExitCode: 0, Stdout: nonEmpty[0].Stdout, Stderr: combinedStderr}
	}
	return HookResult{ExitCode: 0, Stdout: string(encoded) + "\n", Stderr: combinedStderr}
}

func normalizeEventName(event string) string {
	switch event {
	case "preToolUse", "beforeShellExecution":
		return "PreToolUse"
	case "postToolUse", "afterShellExecution":
		return "PostToolUse"
	case "beforeSubmitPrompt":
		return "UserPromptSubmit"
	case "sessionStart":
		return "SessionStart"
	case "stop":
		return "Stop"
	default:
		return event
	}
}

func denyPreToolUse(reason string) HookResult {
	denyOut, _ := json.Marshal(map[string]any{
		"hookSpecificOutput": map[string]any{
			"hookEventName":            "PreToolUse",
			"permissionDecision":       "deny",
			"permissionDecisionReason": reason,
		},
	})
	return HookResult{ExitCode: 0, Stdout: string(denyOut) + "\n"}
}

func (r *Runner) Dispatch(event string, payloadBytes []byte) HookResult {
	event = normalizeEventName(event)
	var payload map[string]any
	_ = json.Unmarshal(payloadBytes, &payload)
	if payload == nil {
		payload = map[string]any{}
	}
	if r.IsCodex {
		return r.dispatchCodex(event, payload, payloadBytes)
	}
	return r.dispatchClaude(event, payload, payloadBytes)
}

const batchHostScript = "hook_batch_host.py"

type scriptCall struct {
	exe   string
	rel   string
	extra []string
}

func (c scriptCall) batchesWith(next scriptCall) bool {
	return c.exe == next.exe && strings.HasSuffix(c.rel, ".py") && strings.HasSuffix(next.rel, ".py") &&
		len(c.extra) == 0 && len(next.extra) == 0
}

func (r *Runner) py(rel string, extra ...string) scriptCall {
	if r.PythonExe == "" && r.ResolvePython != nil {
		r.PythonExe = r.ResolvePython()
	}
	return scriptCall{exe: r.PythonExe, rel: rel, extra: extra}
}

func (r *Runner) py313(rel string, extra ...string) scriptCall {
	if r.Python313 == "" && r.ResolvePy313 != nil {
		r.Python313 = r.ResolvePy313()
	}
	exe := r.Python313
	if exe == "" {
		if r.PythonExe == "" && r.ResolvePython != nil {
			r.PythonExe = r.ResolvePython()
		}
		exe = r.PythonExe
	}
	return scriptCall{exe: exe, rel: rel, extra: extra}
}

func (r *Runner) node(rel string, extra ...string) scriptCall {
	if r.NodeExe == "" && r.ResolveNode != nil {
		r.NodeExe = r.ResolveNode()
	}
	return scriptCall{exe: r.NodeExe, rel: rel, extra: extra}
}

func (r *Runner) dispatchClaude(event string, payload map[string]any, raw []byte) HookResult {
	toolName := stringField(payload, "tool_name")
	toolInput := mapField(payload, "tool_input")
	cwd := stringField(payload, "cwd")
	var calls []scriptCall

	switch event {
	case "PreToolUse":
		switch toolName {
		case "Bash", "PowerShell", "exec_command", "shell_command":
			cmdText := stringField(toolInput, "command")
			if verdict := policy.CheckShellCommand(cmdText); verdict.Blocked {
				return denyPreToolUse(verdict.Reason)
			}
			if verdict := policy.CheckGitHubMergeCommand(cmdText); verdict.Blocked {
				return denyPreToolUse(verdict.Reason)
			}
			if policy.NeedsPythonBashDispatcher(cmdText) {
				calls = append(calls, r.py("blocking/bash_pre_tool_use_dispatcher.py"))
			}
		case "Write", "Edit", "MultiEdit", "apply_patch":
			if isContextBudgetCandidate(toolName, toolInput, cwd) {
				calls = append(calls, r.py("blocking/pre_tool_use_dispatcher.py"))
			}
		case "Read":
			if verdict := policy.CheckImageRead(stringField(toolInput, "file_path")); verdict.Blocked {
				return denyPreToolUse(verdict.Reason)
			}
		case "Grep", "Glob":
			if grepGlobNeedsTranscriptGate(toolInput, cwd) {
				calls = append(calls, r.py("blocking/transcript_root_search_gate.py"))
			}
		case "Agent", "Task":
			calls = append(calls, r.py("blocking/haiku_spawn_slim_gate.py"))
			if !r.isAntigravityBridge() {
				calls = append(calls, r.py("routing/agent_quota_throttle_hook.py"))
			}
			calls = append(calls,
				r.py("routing/subagent_effort_route_hook.py"),
				r.py("routing/spawn_readiness_hook.py"),
				r.py("routing/spawn_oversight_hook.py"),
			)
		case "multi_agent_v1__spawn_agent":
			calls = append(calls,
				r.node("routing/subagent_model_routing.mjs"),
				r.py("routing/spawn_readiness_hook.py"),
				r.py("routing/spawn_oversight_hook.py"),
			)
		case "Workflow", "mcp__github__actions_run_trigger":
			calls = append(calls,
				r.py("routing/spawn_readiness_hook.py"),
				r.py("routing/spawn_oversight_hook.py"),
			)
		case "EnterWorktree":
			calls = append(calls, r.py("lifecycle/enter_worktree_origin_prefetch.py"))
		case "TaskCreate", "TaskUpdate", "TodoWrite":
			calls = append(calls,
				r.py("blocking/task_subject_length_gate.py"),
				r.py("blocking/task_subject_outcome_gate.py"),
			)
		case "Artifact":
			calls = append(calls,
				r.py("blocking/artifact_dark_mode_gate.py"),
				r.py("blocking/artifact_current_page_gate.py"),
				r.py("blocking/sent_file_question_gate.py"),
				r.py("session/artifact_template_pointer.py"),
			)
		case "SendUserFile":
			calls = append(calls,
				r.py("blocking/handoff_packet_gate.py"),
				r.py("blocking/send_user_file_worktree_root_gate.py"),
				r.py("blocking/sent_file_question_gate.py"),
			)
		case "Skill":
			calls = append(calls,
				r.py("blocking/pr_babysit_model_gate.py"),
				r.py("session/artifact_template_pointer.py"),
			)
		case "mcp__claude-artifacts__guide":
			calls = append(calls, r.py("session/artifact_template_pointer.py"))
		case "mcp__hearthbot__start_thread_session":
			calls = append(calls,
				r.py("blocking/handoff_packet_gate.py"),
				r.py("blocking/haiku_spawn_slim_gate.py"),
				r.py("routing/thread_spawn_pace_hook.py"),
				r.py("routing/spawn_readiness_hook.py"),
				r.py("routing/spawn_oversight_hook.py"),
			)
		case "mcp__ccd_session__start_session":
			calls = append(calls, r.py("routing/cloud_start_route_hook.py"))
		case "mcp__hearthbot__start_rc_session", "mcp__hearthbot__start_remote_control":
			calls = append(calls, r.py("routing/spawn_oversight_hook.py"))
		default:
			if rePRLifecycle.MatchString(toolName) {
				calls = append(calls,
					r.py("blocking/pr_lifecycle_skill_gate.py"),
					r.py("blocking/pull_request_judge.py"),
					r.py("advisory/owning_pull_request_note.py"),
				)
			}
			if reResolveThread.MatchString(toolName) {
				calls = append(calls, r.py("blocking/resolve_thread_reply_gate.py"))
			}
			if reCreatePR.MatchString(toolName) {
				calls = append(calls, r.py("advisory/pieces_per_level_note.py"))
			}
			if reMergeReview.MatchString(toolName) {
				calls = append(calls, r.py("blocking/merge_review_gate.py"))
			}
			if reAskCardGate.MatchString(toolName) {
				if !r.isAntigravityBridge() {
					calls = append(calls, r.py("blocking/ask_judge.py"))
				}
				calls = append(calls,
					r.py("blocking/operator_route_message_gate.py"),
					r.py("blocking/text_art_gate.py"),
					r.py("blocking/deferred_pull_request_gate.py"),
				)
			}
			if reUpdateMessage.MatchString(toolName) {
				calls = append(calls, r.py("blocking/edit_marker_gate.py"))
			}
			if reIssueComment.MatchString(toolName) {
				calls = append(calls, r.py("blocking/issue_close_handoff_gate.py"))
			}
			if reWakeup.MatchString(toolName) {
				calls = append(calls, r.py("blocking/wakeup_cap_gate.py"))
			}
		}
		if toolName == "mcp__github__actions_run_trigger" {
			calls = append(calls,
				r.py("blocking/pr_lifecycle_skill_gate.py"),
				r.py("blocking/pull_request_judge.py"),
				r.py("advisory/owning_pull_request_note.py"),
			)
		}
		if toolName != "Skill" && rePRBabysit.MatchString(toolName) &&
			(toolName != "Read" || strings.Contains(strings.ToLower(stringField(toolInput, "file_path")), "babysit")) {
			calls = append(calls, r.py("blocking/pr_babysit_model_gate.py"))
		}
		if toolName != "SendUserFile" && toolName != "mcp__hearthbot__start_thread_session" && reHandoffPacket.MatchString(toolName) {
			calls = append(calls, r.py("blocking/handoff_packet_gate.py"))
		}
		if rePlainLanguagePost.MatchString(toolName) {
			calls = append(calls, r.py("blocking/plain_language_post_gate.py"))
		}
		if needsNestedProjectHooks() {
			calls = append(calls, r.py("lifecycle/nested_project_hooks.py"))
		}
		if stepNotesEnabled(r.ConfigDir) {
			calls = append(calls, r.py("blocking/step_note_gate.py"))
		}
		return r.runCalls(event, calls, raw, 1 == 1)

	case "PostToolUse":
		switch toolName {
		case "Write", "Edit", "MultiEdit":
			calls = append(calls,
				r.py("validation/post_tool_use_dispatcher.py"),
				r.py("observability/session_file_edit_tracker.py"),
			)
		case "apply_patch":
			calls = append(calls, r.py("observability/session_file_edit_tracker.py"))
		case "Artifact":
			calls = append(calls, r.py("session/artifact_link_record.py"))
		case "Bash", "PowerShell":
			if toolName == "PowerShell" || !policy.IsPlainRead(stringField(toolInput, "command")) {
				calls = append(calls, r.py("blocking/bash_post_call_dispatcher.py"))
			}
		}
		if reOwnedPRPost.MatchString(toolName) {
			calls = append(calls, r.py("advisory/owned_pr_review_loop.py"), r.py("advisory/cleanup_label.py"))
		}
		if reVerifyBeforeAct.MatchString(toolName) {
			calls = append(calls, r.py("blocking/verify_before_acting.py"))
		}
		if stringField(payload, "agent_id") == "" && !stepNotesEnabled(r.ConfigDir) && fileExists(stringField(payload, "transcript_path")) {
			calls = append(calls, r.py("advisory/chat_note_reminder.py"))
		}
		return r.runCalls(event, calls, raw, false)

	case "UserPromptSubmit":
		prompt := stringField(payload, "prompt")
		transcript := stringField(payload, "transcript_path")
		calls = append(calls, r.py("blocking/chosen_account_gate.py"))
		if fileExists(transcript) {
			calls = append(calls, r.py("session/skill_loaded_reminder.py"))
		}
		if needsNestedProjectHooks() {
			calls = append(calls, r.py("lifecycle/nested_project_hooks.py"))
		}
		if prompt != "" {
			calls = append(calls, r.py("session/tracking_nudge.py"))
		}
		if stringField(payload, "session_id") != "" && fileExists(filepath.Join(os.TempDir(), "claude-plugin-baseline-"+stringField(payload, "session_id")+".json")) {
			calls = append(calls, r.py("session/plugin_change_warning.py"))
		}
		if strings.TrimSpace(os.Getenv("CLAUDE_TURN_REVIEW_REPOSITORIES")) != "" {
			calls = append(calls, r.py("blocking/turn_review_gate.py"))
		}
		if promptStartsWithBackgroundEnvelope(prompt) && fileExists(transcript) {
			calls = append(calls, r.py("session/background_silence_prompt.py"))
		}
		if strings.Contains(strings.ToLower(prompt), "nocards") {
			calls = append(calls, r.py("session/closing_question_gate_bypass.py"))
		}
		calls = append(calls, r.py("session/child_session_logs_prompt.py"))
		if prompt != "" {
			calls = append(calls, r.py("session/smallest_change_note.py"))
		}
		return r.runCalls(event, calls, raw, false)

	case "Stop":
		calls = append(calls,
			r.py("blocking/final_reply_gate.py"),
			r.py("blocking/deferred_pull_request_gate.py"),
			r.py("blocking/open_tasks_stop_gate.py"),
			r.py("blocking/auto_mode_refusal_stop_gate.py"),
			r.py("blocking/agent_status_refresh_stop_gate.py"),
		)
		if strings.TrimSpace(os.Getenv("CLAUDE_TURN_REVIEW_REPOSITORIES")) != "" {
			r.startDetached(r.py("blocking/turn_review_gate.py"), raw)
		}
		return r.runCalls(event, calls, raw, 1 == 1)

	case "SubagentStop":
		calls = append(calls, r.py("lifecycle/push_review_record.py"))
		return r.runCalls(event, calls, raw, false)

	case "SessionStart":
		source := stringField(payload, "source")
		if source == "compact" {
			calls = append(calls,
				r.py("session/skill_loaded_reminder.py"),
				r.py("session/compaction_recall_prompt.py"),
			)
		} else {
			calls = append(calls,
				r.py("session/plugin_data_dir_cleanup.py"),
				r.py("session/session_env_cleanup.py"),
				r.py("session/session_edit_tracker_cleanup.py"),
				r.py("session/working_style_prompt.py"),
				r.py("session/advisor_rules_prompt.py"),
				r.py("session/orchestrator_auto_starter.py"),
				r.py("session/plugin_session_baseline_writer.py"),
			)
			if needsNestedProjectHooks() {
				calls = append(calls, r.py("lifecycle/nested_project_hooks.py"))
			}
		}
		return r.runCalls(event, calls, raw, false)

	case "SessionEnd":
		calls = append(calls,
			r.py("lifecycle/session_end_cleanup.py"),
			r.py("session/session_edit_tracker_cleanup.py"),
		)
		return r.runCalls(event, calls, raw, false)

	case "SubagentStart":
		if stringField(payload, "agent_type") == "workflow-subagent" || stringField(payload, "matcher") == "workflow-subagent" {
			calls = append(calls, r.py("session/skill_loaded_reminder.py"))
		}
		return r.runCalls(event, calls, raw, false)

	case "PermissionDenied":
		calls = append(calls, r.py("advisory/auto_mode_denial_quick_fix.py"))
		return r.runCalls(event, calls, raw, false)
	}
	return HookResult{}
}

func (r *Runner) dispatchCodex(event string, payload map[string]any, raw []byte) HookResult {
	toolName := stringField(payload, "tool_name")
	var calls []scriptCall
	switch event {
	case "PreToolUse":
		switch toolName {
		case "multi_agent_v1__spawn_agent":
			calls = append(calls,
				r.node("routing/subagent_model_routing.mjs"),
				r.py("routing/spawn_readiness_hook.py"),
				r.py("routing/spawn_oversight_hook.py"),
			)
		}
		return r.runCalls(event, calls, raw, 1 == 1)

	case "PostToolUse":
		if reCodexOwnedPRPost.MatchString(toolName) {
			cmd := stringField(mapField(payload, "tool_input"), "command")
			if toolName != "Bash" && toolName != "PowerShell" && toolName != "exec_command" && toolName != "shell_command" {
				calls = append(calls, r.py("advisory/owned_pr_review_loop.py"))
			} else if strings.Contains(strings.ToLower(cmd), "gh ") || strings.Contains(strings.ToLower(cmd), "pull") || strings.Contains(strings.ToLower(cmd), "pr ") {
				calls = append(calls, r.py("advisory/owned_pr_review_loop.py"))
			}
		}
		return r.runCalls(event, calls, raw, false)

	case "UserPromptSubmit":
		prompt := stringField(payload, "prompt")
		transcript := stringField(payload, "transcript_path")
		if fileExists(transcript) {
			calls = append(calls, r.py("session/skill_loaded_reminder.py"))
		}
		if needsNestedProjectHooks() {
			calls = append(calls, r.py("lifecycle/nested_project_hooks.py"))
		}
		if prompt != "" {
			calls = append(calls, r.py("session/tracking_nudge.py"))
		}
		if stringField(payload, "session_id") != "" && fileExists(filepath.Join(os.TempDir(), "claude-plugin-baseline-"+stringField(payload, "session_id")+".json")) {
			calls = append(calls, r.py("session/plugin_change_warning.py"))
		}
		if promptStartsWithBackgroundEnvelope(prompt) && fileExists(transcript) {
			calls = append(calls, r.py("session/background_silence_prompt.py"))
		}
		if strings.Contains(strings.ToLower(prompt), "nocards") {
			calls = append(calls, r.py("session/closing_question_gate_bypass.py"))
		}
		if prompt != "" {
			calls = append(calls, r.py("session/smallest_change_note.py"))
		}
		return r.runCalls(event, calls, raw, false)

	case "SessionStart":
		if stringField(payload, "source") == "compact" {
			calls = append(calls,
				r.py("session/compaction_recall_prompt.py", "--codex"),
			)
		}
		return r.runCalls(event, calls, raw, false)

	case "Stop":
		calls = append(calls, r.py("blocking/open_tasks_stop_gate.py"))
		return r.runCalls(event, calls, raw, 1 == 1)

	case "SubagentStop":
		calls = append(calls, r.py("blocking/open_tasks_stop_gate.py", "--codex-child-stop"))
		return r.runCalls(event, calls, raw, 1 == 1)
	}
	return HookResult{}
}

func (r *Runner) runCalls(event string, calls []scriptCall, raw []byte, shortCircuitOnDeny bool) HookResult {
	stopMode := "run-all"
	if shortCircuitOnDeny {
		stopMode = "stop-on-deny"
	}
	canBatch := fileExists(r.scriptPath(batchHostScript))
	var results []HookResult
	for start := 0; start < len(calls); {
		end := start + 1
		for canBatch && end < len(calls) && calls[start].batchesWith(calls[end]) {
			end++
		}
		var ran []HookResult
		if end-start > 1 {
			ran = r.runBatch(calls[start:end], raw, stopMode)
			canBatch = ran != nil
		}
		if ran == nil {
			end = start + 1
			ran = []HookResult{r.runScript(calls[start].exe, calls[start].rel, calls[start].extra, raw)}
		}
		results = append(results, ran...)
		start = end
		last := ran[len(ran)-1]
		decision, _, _, _, _, _ := parseHookDecision(last.Stdout)
		if last.ExitCode == 2 || shortCircuitOnDeny && (decision == "deny" || decision == "block") {
			break
		}
	}
	return aggregateResults(event, results)
}

func WriteResult(res HookResult, stdout io.Writer, stderr io.Writer) int {
	if res.Stdout != "" {
		_, _ = io.WriteString(stdout, res.Stdout)
	}
	if res.Stderr != "" {
		_, _ = io.WriteString(stderr, res.Stderr)
	}
	return res.ExitCode
}
