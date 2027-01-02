package main

import (
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"runtime/debug"
	"slices"
	"strconv"
	"strings"
	"time"

	"cdehooks/internal/bridge"
	"cdehooks/internal/daemon"
	"cdehooks/internal/dispatch"
	"cdehooks/internal/ghbroker"
	"cdehooks/internal/githook"
	"cdehooks/internal/policy"
	"cdehooks/internal/prune"
)

func main() {
	os.Exit(run(os.Args[1:], os.Stdin, os.Stdout, os.Stderr))
}

func defaultConfigDir(isCodex bool) string {
	if !isCodex {
		if env := os.Getenv("CLAUDE_CONFIG_DIR"); env != "" {
			return env
		}
	} else {
		if env := os.Getenv("CODEX_HOME"); env != "" {
			return env
		}
	}
	home, err := os.UserHomeDir()
	if err != nil {
		return ""
	}
	if isCodex {
		return filepath.Join(home, ".codex")
	}
	return filepath.Join(home, ".claude")
}

func resolveExecutable(candidate string) (string, bool) {
	if candidate == "" {
		return "", false
	}
	if strings.ContainsAny(candidate, `/\`) {
		if info, err := os.Stat(candidate); err == nil && !info.IsDir() {
			return candidate, true
		}
	} else if resolved, err := exec.LookPath(candidate); err == nil {
		return resolved, true
	}
	return "", false
}

func resolvePython(preferred string) string {
	if resolved, ok := resolveExecutable(preferred); ok {
		return resolved
	}
	if runtime.GOOS == "windows" {
		home, _ := os.UserHomeDir()
		candidates := []string{
			filepath.Join(home, "AppData", "Local", "Python", "pythoncore-3.14-64", "python.exe"),
			`C:\Python313\python.exe`,
		}
		for _, c := range candidates {
			if _, err := os.Stat(c); err == nil {
				return c
			}
		}
		if p, err := exec.LookPath("python"); err == nil {
			return p
		}
	}
	if p, err := exec.LookPath("python3"); err == nil {
		return p
	}
	if p, err := exec.LookPath("python"); err == nil {
		return p
	}
	return "python3"
}

func resolvePython313() string {
	if runtime.GOOS == "windows" {
		if _, err := os.Stat(`C:\Python313\python.exe`); err == nil {
			return `C:\Python313\python.exe`
		}
	}
	return resolvePython("")
}

func resolveNode() string {
	if p, err := exec.LookPath("node"); err == nil {
		return p
	}
	return "node"
}

func run(args []string, stdin io.Reader, stdout io.Writer, stderr io.Writer) (exitCode int) {
	defer func() {
		if rec := recover(); rec != nil {
			fmt.Fprintf(stderr, "cde-hooks %v: panic: %v\n%s", args, rec, debug.Stack())
			exitCode = 1
		}
	}()
	if len(args) == 0 {
		fmt.Fprintln(stderr, "usage: cde-hooks <claude|codex|bridge|git-hook|prune-settings> ...")
		return 1
	}
	switch args[0] {
	case "check-install":
		return 0
	case "serve":
		return runServeWithTokenSource(args[1:], ghbroker.DefaultTokenSource(), stderr)
	case "call":
		if len(args) < 3 {
			fmt.Fprintln(stderr, "usage: cde-hooks call <claude|codex|cursor|antigravity> <event> [--state-dir DIR] [--config-dir DIR] [--hooks-dir DIR] [--scope SCOPE] [--timeout SECONDS]")
			return 1
		}
		rtName := args[1]
		eventName := args[2]
		defaultTimeout := 120
		switch eventName {
		case "SessionStart":
			defaultTimeout = 1800
		case "Stop":
			defaultTimeout = 300
		}
		fs := flag.NewFlagSet("call", flag.ContinueOnError)
		fs.SetOutput(stderr)
		stateDir := fs.String("state-dir", daemon.DefaultStateDir(), "")
		configDir := fs.String("config-dir", defaultConfigDir(rtName == "codex"), "")
		hooksDir := fs.String("hooks-dir", "", "")
		scope := fs.String("scope", bridge.ScopeGlobal, "")
		timeoutSec := fs.Int("timeout", defaultTimeout, "")
		if err := fs.Parse(args[3:]); err != nil {
			return 1
		}
		payload, err := io.ReadAll(stdin)
		if err != nil {
			return 0
		}
		cwd, _ := os.Getwd()
		rawEnv := os.Environ()
		envMap := make(map[string]string, len(rawEnv))
		for _, entry := range rawEnv {
			if k, v, ok := strings.Cut(entry, "="); ok && k != "" {
				envMap[k] = v
			}
		}
		envMap["CDE_HOOKS_CALLER_PID"] = strconv.Itoa(os.Getpid())
		req := daemon.Request{
			Runtime:   rtName,
			Event:     eventName,
			Scope:     *scope,
			ConfigDir: *configDir,
			HooksDir:  *hooksDir,
			Cwd:       cwd,
			Env:       envMap,
			Payload:   payload,
		}
		callTimeout := time.Duration(*timeoutSec) * time.Second
		if callTimeout <= 0 {
			callTimeout = 120 * time.Second
		}
		resp, err := daemon.EnsureAndCall(*stateDir, "", req, callTimeout)
		if err != nil {
			if daemon.WasRequestSent(err) {
				fmt.Fprintln(stderr, err)
				return 1
			}
			resp = handleDaemonRequest(req)
		}
		if resp.Stdout != "" {
			_, _ = io.WriteString(stdout, resp.Stdout)
		}
		if resp.Stderr != "" {
			_, _ = io.WriteString(stderr, resp.Stderr)
		}
		return resp.ExitCode
	case "hold":
		daemon.HoldRetiredServerOpen(strings.Join(args[1:], " "), time.Minute)
		return 0
	case "ping", "stop", "retire":
		fs := flag.NewFlagSet(args[0], flag.ContinueOnError)
		fs.SetOutput(stderr)
		stateDir := fs.String("state-dir", daemon.DefaultStateDir(), "")
		if err := fs.Parse(args[1:]); err != nil {
			return 1
		}
		var (
			resp daemon.Response
			err  error
		)
		switch args[0] {
		case "stop":
			resp, err = daemon.StopAndWait(*stateDir, 3*time.Second)
		case "retire":
			var retiredPath string
			if retiredPath, err = daemon.Retire(*stateDir); err == nil && retiredPath != "" {
				err = daemon.StartDetached("", "hold", retiredPath)
			}
		default:
			resp, err = daemon.Call(*stateDir, daemon.Request{Action: args[0]}, 3*time.Second)
		}
		if err != nil {
			fmt.Fprintln(stderr, err)
			return 1
		}
		if resp.Stdout != "" {
			_, _ = io.WriteString(stdout, resp.Stdout)
		}
		if resp.Stderr != "" {
			_, _ = io.WriteString(stderr, resp.Stderr)
		}
		return resp.ExitCode
	case "managed-hook":
		if len(args) < 4 {
			fmt.Fprintln(stderr, "usage: cde-hooks managed-hook <policy> <python> <script> ...")
			return 1
		}
		payload, err := io.ReadAll(stdin)
		if err != nil {
			return 1
		}
		if args[1] == "antigravity-bridge" {
			bridgeArgs := args[4:]
			if isManagedAntigravityBridgeArgs(bridgeArgs) {
				if verdict, dispatched := bridge.TryManagedPreToolUse(bridgeArgs[5], payload); dispatched {
					_ = json.NewEncoder(stdout).Encode(verdict)
					return 0
				}
			}
		}
		if dispatch.ManagedHookIsQuiet(args[1], payload) {
			return 0
		}
		return runFallback(args[2], args[3:], payload, stdout, stderr)

	case "claude", "codex":
		isCodex := args[0] == "codex"
		fs := flag.NewFlagSet(args[0], flag.ContinueOnError)
		fs.SetOutput(stderr)
		configDir := fs.String("config-dir", defaultConfigDir(isCodex), "")
		hooksDir := fs.String("hooks-dir", "", "")
		pythonExe := fs.String("python", "", "")
		if len(args) < 2 {
			fmt.Fprintf(stderr, "usage: cde-hooks %s <event> [--config-dir DIR]\n", args[0])
			return 1
		}
		event := args[1]
		if err := fs.Parse(args[2:]); err != nil {
			return 1
		}
		resolvedHooks := *hooksDir
		if resolvedHooks == "" {
			resolvedHooks = filepath.Join(*configDir, "hooks")
		}
		payload, err := io.ReadAll(stdin)
		if err != nil {
			return 0
		}
		runner := &dispatch.Runner{
			HooksDir:      resolvedHooks,
			ConfigDir:     *configDir,
			PythonExe:     *pythonExe,
			ResolvePython: func() string { return resolvePython(*pythonExe) },
			ResolvePy313:  resolvePython313,
			ResolveNode:   resolveNode,
			IsCodex:       isCodex,
		}
		res := runner.Dispatch(event, payload)
		return dispatch.WriteResult(res, stdout, stderr)

	case "git-hook":
		if len(args) < 2 {
			fmt.Fprintln(stderr, "usage: cde-hooks git-hook <pre-commit|pre-push|post-commit>")
			return 1
		}
		hookName := args[1]
		fs := flag.NewFlagSet("git-hook", flag.ContinueOnError)
		fs.SetOutput(stderr)
		configDir := fs.String("config-dir", defaultConfigDir(false), "")
		hooksDir := fs.String("hooks-dir", "", "")
		pythonExe := fs.String("python", "", "")
		fallbackShim := fs.String("fallback-shim", "", "")
		fallbackPython := fs.String("fallback-python", "", "")
		if err := fs.Parse(args[2:]); err != nil {
			if hookName == "pre-push" {
				return 1
			}
			return 0
		}
		if *fallbackShim != "" && hookName == "pre-push" {
			payload, err := io.ReadAll(stdin)
			if err != nil {
				fmt.Fprintf(stderr, "claude-dev-env: failed to read pre-push stdin: %v\n", err)
				return 1
			}
			if !githook.SupportsNativePushInput(payload) {
				fallbackExe := *fallbackPython
				if fallbackExe == "" {
					fallbackExe = resolvePython(*pythonExe)
				}
				return runFallback(fallbackExe, append([]string{*fallbackShim}, fs.Args()...), payload, stdout, stderr)
			}
			stdin = bytes.NewReader(payload)
		}
		resolvedHooks := *hooksDir
		if resolvedHooks == "" {
			resolvedHooks = filepath.Join(*configDir, "hooks")
		}
		cwd, _ := os.Getwd()
		selfShimPath, hookArgs := unwrapGitHookShimInvocation(hookName, *fallbackPython, *fallbackShim, fs.Args())
		selectedPython, selectedPythonPrefixArgs := resolveGitHookPython(hookName, *pythonExe, *fallbackPython, *fallbackShim, fs.Args())
		return githook.RunWithPython(hookName, cwd, resolvedHooks, selectedPython, selectedPythonPrefixArgs, selfShimPath, hookArgs, stdin, stdout, stderr)

	case "bridge":
		fs := flag.NewFlagSet("bridge", flag.ContinueOnError)
		fs.SetOutput(stderr)
		event := fs.String("event", "", "")
		scope := fs.String("scope", bridge.ScopeGlobal, "")
		claudeHome := fs.String("claude-home", defaultConfigDir(false), "")
		if err := fs.Parse(args[1:]); err != nil {
			if err == flag.ErrHelp {
				return 0
			}
			return 2
		}
		if fs.NArg() != 0 || !bridge.SupportedEvent(*event) || !bridge.SupportedScope(*scope) {
			fmt.Fprintln(stderr, "usage: cde-hooks bridge --event <event> [--scope global|workspace|all] [--claude-home DIR]")
			return 2
		}
		raw, _ := io.ReadAll(stdin)
		var payload map[string]any
		_ = json.Unmarshal(raw, &payload)
		if payload == nil {
			payload = map[string]any{}
		}
		verdict := bridge.DispatchEvent(*event, *scope, payload, *claudeHome)
		encoded, _ := json.Marshal(verdict)
		_, _ = stdout.Write(append(encoded, '\n'))
		return 0

	case "prune-settings":
		fs := flag.NewFlagSet("prune-settings", flag.ContinueOnError)
		fs.SetOutput(stderr)
		settingsPath := fs.String("settings", filepath.Join(defaultConfigDir(false), "settings.json"), "")
		dryRun := fs.Bool("dry-run", false, "")
		if err := fs.Parse(args[1:]); err != nil {
			return 1
		}
		report, err := prune.PruneFile(*settingsPath, *dryRun)
		if err != nil {
			fmt.Fprintln(stderr, err)
			return 1
		}
		encoded, _ := json.MarshalIndent(report, "", "  ")
		_, _ = stdout.Write(append(encoded, '\n'))
		return 0

	default:
		fmt.Fprintf(stderr, "cde-hooks: unknown subcommand %q\n", args[0])
		return 1
	}
}

const fallbackShellWrapperScript = `exec "$0" "$@"`

func unwrapGitHookShimInvocation(
	hookName string,
	fallbackPython string,
	fallbackShim string,
	fallbackArgs []string,
) (string, []string) {
	if index := wrappedShimIndex(hookName, fallbackPython, fallbackShim, fallbackArgs); index >= 0 {
		return fallbackArgs[index], fallbackArgs[index+1:]
	}
	return fallbackShim, fallbackArgs
}

func wrappedShimIndex(hookName, fallbackPython, fallbackShim string, fallbackArgs []string) int {
	shellName := strings.ToLower(fallbackPython[strings.LastIndexAny(fallbackPython, `/\`)+1:])
	if (shellName == "sh" || shellName == "sh.exe") &&
		fallbackShim == "-c" &&
		len(fallbackArgs) >= 3 &&
		fallbackArgs[0] == fallbackShellWrapperScript {
		for index := 2; index < len(fallbackArgs); index++ {
			if filepath.Base(fallbackArgs[index]) == hookName {
				return index
			}
		}
	}
	return -1
}

func resolveGitHookPython(hookName, pythonFlag, fallbackPython, fallbackShim string, fallbackArgs []string) (string, []string) {
	if pythonFlag != "" || fallbackPython == "" {
		return resolvePython(pythonFlag), nil
	}
	if index := wrappedShimIndex(hookName, fallbackPython, fallbackShim, fallbackArgs); index >= 0 {
		if resolved, ok := resolveExecutable(fallbackArgs[1]); ok {
			return resolved, fallbackArgs[2:index]
		}
		return resolvePython(""), nil
	}
	if resolved, ok := resolveExecutable(fallbackPython); ok {
		return resolved, nil
	}
	return fallbackPython, nil
}

func runFallback(executable string, args []string, payload []byte, stdout io.Writer, stderr io.Writer) int {
	command := exec.Command(executable, args...)
	daemon.HideSubprocessWindow(command)
	command.Stdin = bytes.NewReader(payload)
	command.Stdout = stdout
	command.Stderr = stderr
	if err := command.Run(); err != nil {
		if exitError, ok := err.(*exec.ExitError); ok && exitError.ExitCode() >= 0 {
			return exitError.ExitCode()
		}
		fmt.Fprintln(stderr, err)
		return 1
	}
	return 0
}

func generateProxyToken() (string, error) {
	buf := make([]byte, 32)
	if _, err := rand.Read(buf); err != nil {
		return "", err
	}
	return hex.EncodeToString(buf), nil
}

func runServeWithTokenSource(args []string, tokSrc ghbroker.TokenSource, stderr io.Writer) int {
	fs := flag.NewFlagSet("serve", flag.ContinueOnError)
	fs.SetOutput(stderr)
	stateDir := fs.String("state-dir", daemon.DefaultStateDir(), "")
	idle := fs.Duration("idle", 15*time.Minute, "")
	useTCP := fs.Bool("tcp", false, "")
	ghProxyAddr := fs.String("gh-proxy-addr", "", "")
	ghUpstream := fs.String("gh-upstream", "https://api.github.com", "")
	if err := fs.Parse(args); err != nil {
		return 1
	}
	ghProxyExplicit := false
	fs.Visit(func(f *flag.Flag) {
		if f.Name == "gh-proxy-addr" {
			ghProxyExplicit = true
		}
	})
	var ghSrv *http.Server
	boundGHProxyAddr := ""
	boundGHProxyToken := ""
	lowerProxyFlag := strings.ToLower(strings.TrimSpace(*ghProxyAddr))
	if ghProxyExplicit && lowerProxyFlag != "" && lowerProxyFlag != "off" && lowerProxyFlag != "none" && lowerProxyFlag != "auto" {
		if !ghbroker.IsLoopbackBindAddr(*ghProxyAddr) {
			fmt.Fprintf(stderr, "cde-hooks: --gh-proxy-addr must bind a loopback address, got %q\n", *ghProxyAddr)
			return 1
		}
		proxyToken, err := generateProxyToken()
		if err != nil {
			fmt.Fprintln(stderr, err)
			return 1
		}
		proxyHandler, err := ghbroker.NewProxy(*ghUpstream, tokSrc, nil)
		if err != nil {
			fmt.Fprintln(stderr, err)
			return 1
		}
		proxyHandler.AuthToken = proxyToken
		ln, err := net.Listen("tcp", *ghProxyAddr)
		if err != nil {
			fmt.Fprintln(stderr, err)
			return 1
		}
		boundGHProxyAddr = ln.Addr().String()
		boundGHProxyToken = proxyToken
		ghSrv = &http.Server{Handler: proxyHandler, ReadHeaderTimeout: 10 * time.Second}
		go func() { _ = ghSrv.Serve(ln) }()
		defer func() { _ = ghSrv.Close() }()
	} else if !ghProxyExplicit || lowerProxyFlag == "auto" {
		if tokSrc != nil {
			if _, tokErr := tokSrc.Token(); tokErr == nil {
				if proxyToken, err := generateProxyToken(); err != nil {
					fmt.Fprintf(stderr, "cde-hooks: gh proxy auto-start skipped: %v\n", err)
				} else if proxyHandler, err := ghbroker.NewProxy(*ghUpstream, tokSrc, nil); err != nil {
					fmt.Fprintf(stderr, "cde-hooks: gh proxy auto-start skipped: %v\n", err)
				} else if ln, err := net.Listen("tcp", "127.0.0.1:0"); err != nil {
					fmt.Fprintf(stderr, "cde-hooks: gh proxy auto-start skipped: %v\n", err)
				} else {
					proxyHandler.AuthToken = proxyToken
					boundGHProxyAddr = ln.Addr().String()
					boundGHProxyToken = proxyToken
					ghSrv = &http.Server{Handler: proxyHandler, ReadHeaderTimeout: 10 * time.Second}
					go func() { _ = ghSrv.Serve(ln) }()
					defer func() { _ = ghSrv.Close() }()
				}
			}
		}
	}
	srv := &daemon.Server{
		StateDir:     *stateDir,
		UseTCP:       *useTCP,
		IdleTimeout:  *idle,
		GHProxyAddr:  boundGHProxyAddr,
		GHProxyToken: boundGHProxyToken,
		Handler: func(req daemon.Request) daemon.Response {
			return handleDaemonRequestWithProxy(req, boundGHProxyAddr, boundGHProxyToken)
		},
	}
	if _, err := srv.Start(); err != nil {
		fmt.Fprintln(stderr, err)
		return 1
	}
	if err := srv.Serve(); err != nil {
		fmt.Fprintln(stderr, err)
		return 1
	}
	return 0
}

func handleDaemonRequest(req daemon.Request) daemon.Response {
	return handleDaemonRequestWithProxy(req, "", "")
}

func handleDaemonRequestWithProxy(req daemon.Request, ghProxyAddr string, ghProxyToken string) daemon.Response {
	configDir := req.ConfigDir
	if configDir == "" {
		configDir = defaultConfigDir(req.Runtime == "codex")
	}
	hooksDir := req.HooksDir
	if hooksDir == "" {
		hooksDir = filepath.Join(configDir, "hooks")
	}
	if req.Runtime == "antigravity" {
		scope := req.Scope
		if scope == "" {
			scope = bridge.ScopeGlobal
		}
		var payload map[string]any
		_ = json.Unmarshal(req.Payload, &payload)
		if payload == nil {
			payload = map[string]any{}
		}
		if req.Event == "PreToolUse" {
			if fastVerdict, handled := tryFastAntigravityPreToolUse(payload); handled &&
				(fastVerdict["decision"] != "allow" || scope == bridge.ScopeGlobal || !bridge.HasWorkspaceSettings(payload)) {
				encoded, _ := json.Marshal(fastVerdict)
				return daemon.Response{ExitCode: 0, Stdout: string(encoded) + "\n"}
			}
		}
		daemonFn := func(claudeEvent string, eventPayload []byte, eventCwd string) (int, string, string) {
			effectiveCwd := eventCwd
			if effectiveCwd == "" {
				effectiveCwd = req.Cwd
			}
			agEnv := make(map[string]string, len(req.Env)+1)
			if len(req.Env) > 0 {
				for k, v := range req.Env {
					agEnv[k] = v
				}
			} else {
				for _, entry := range os.Environ() {
					if eq := strings.IndexByte(entry, '='); eq > 0 {
						agEnv[entry[:eq]] = entry[eq+1:]
					}
				}
			}
			agEnv["ANTIGRAVITY_HOOK_BRIDGE"] = "1"
			r := &dispatch.Runner{
				HooksDir:      hooksDir,
				ConfigDir:     configDir,
				GHProxyAddr:   ghProxyAddr,
				GHProxyToken:  ghProxyToken,
				Cwd:           effectiveCwd,
				Env:           agEnv,
				ResolvePython: func() string { return resolvePython("") },
				ResolvePy313:  resolvePython313,
				ResolveNode:   resolveNode,
			}
			res := r.Dispatch(claudeEvent, eventPayload)
			return res.ExitCode, res.Stdout, res.Stderr
		}
		verdict := bridge.DispatchEventWithRunner(req.Event, scope, payload, configDir, ghProxyAddr, ghProxyToken, daemonFn)
		encoded, _ := json.Marshal(verdict)
		return daemon.Response{ExitCode: 0, Stdout: string(encoded) + "\n"}
	}
	rawPayload := req.Payload
	dispatchEvent := req.Event
	if req.Runtime == "cursor" {
		dispatchEvent = normalizeCursorEvent(req.Event)
		rawPayload = normalizeCursorPayload(rawPayload, req.Cwd, dispatchEvent)
	}
	runner := &dispatch.Runner{
		HooksDir:      hooksDir,
		ConfigDir:     configDir,
		GHProxyAddr:   ghProxyAddr,
		GHProxyToken:  ghProxyToken,
		Cwd:           req.Cwd,
		Env:           req.Env,
		ResolvePython: func() string { return resolvePython("") },
		ResolvePy313:  resolvePython313,
		ResolveNode:   resolveNode,
		IsCodex:       req.Runtime == "codex",
	}
	res := runner.Dispatch(dispatchEvent, rawPayload)
	if req.Runtime == "cursor" {
		return formatCursorResponse(res)
	}
	return daemon.Response{
		ExitCode: res.ExitCode,
		Stdout:   res.Stdout,
		Stderr:   res.Stderr,
	}
}

func normalizeCursorEvent(event string) string {
	switch event {
	case "sessionStart":
		return "SessionStart"
	case "beforeSubmitPrompt":
		return "UserPromptSubmit"
	case "beforeShellExecution", "preToolUse":
		return "PreToolUse"
	case "postToolUse":
		return "PostToolUse"
	case "stop":
		return "Stop"
	default:
		return event
	}
}

func normalizeCursorToolName(toolName string) string {
	switch toolName {
	case "Shell":
		return "Bash"
	case "StrReplace":
		return "Edit"
	default:
		return toolName
	}
}

func normalizeCursorPayload(raw []byte, defaultCwd string, dispatchEvent string) []byte {
	var payload map[string]any
	if json.Unmarshal(raw, &payload) != nil || payload == nil {
		return raw
	}
	if toolName, hasToolName := payload["tool_name"].(string); hasToolName {
		mapped := normalizeCursorToolName(toolName)
		payload["tool_name"] = mapped
		if _, hasEvent := payload["hook_event_name"]; !hasEvent && dispatchEvent != "" {
			payload["hook_event_name"] = dispatchEvent
		}
		if normalized, err := json.Marshal(payload); err == nil {
			return normalized
		}
		return raw
	}
	cmdText, hasCmd := payload["command"].(string)
	if !hasCmd || cmdText == "" {
		changed := false
		if _, hasEvent := payload["hook_event_name"]; !hasEvent && dispatchEvent != "" {
			payload["hook_event_name"] = dispatchEvent
			changed = true
		}
		if cwd, _ := payload["cwd"].(string); cwd == "" && defaultCwd != "" {
			payload["cwd"] = defaultCwd
			changed = true
		}
		if changed {
			if normalized, err := json.Marshal(payload); err == nil {
				return normalized
			}
		}
		return raw
	}
	cwd, _ := payload["cwd"].(string)
	if cwd == "" {
		cwd = defaultCwd
	}
	eventName := dispatchEvent
	if eventName == "" {
		eventName = "PreToolUse"
	}
	normalized, err := json.Marshal(map[string]any{
		"hook_event_name": eventName,
		"tool_name":       "Bash",
		"tool_input":      map[string]any{"command": cmdText},
		"cwd":             cwd,
	})
	if err != nil {
		return raw
	}
	return normalized
}

func cursorPermissionResponse(permission, reason string) daemon.Response {
	if reason == "" {
		reason = "Blocked by hook."
	}
	encoded, _ := json.Marshal(map[string]any{
		"permission":    permission,
		"user_message":  reason,
		"agent_message": reason,
	})
	return daemon.Response{ExitCode: 0, Stdout: string(encoded) + "\n"}
}

func formatCursorResponse(res dispatch.HookResult) daemon.Response {
	if res.ExitCode == 2 {
		return cursorPermissionResponse("deny", strings.TrimSpace(res.Stderr))
	}
	trimmed := strings.TrimSpace(res.Stdout)
	if strings.HasPrefix(trimmed, "{") {
		var parsed map[string]any
		if json.Unmarshal([]byte(trimmed), &parsed) == nil {
			if decision, _ := parsed["decision"].(string); decision == "block" || decision == "deny" {
				reason, _ := parsed["reason"].(string)
				return cursorPermissionResponse("deny", reason)
			}
			if spec, ok := parsed["hookSpecificOutput"].(map[string]any); ok {
				decision, _ := spec["permissionDecision"].(string)
				reason, _ := spec["permissionDecisionReason"].(string)
				if decision == "deny" || decision == "ask" {
					return cursorPermissionResponse(decision, reason)
				}
			}
		}
	}
	return daemon.Response{
		ExitCode: res.ExitCode,
		Stdout:   res.Stdout,
		Stderr:   res.Stderr,
	}
}

func tryFastAntigravityPreToolUse(payload map[string]any) (map[string]any, bool) {
	isNativeToolCall := false
	var toolName string
	var toolInput map[string]any
	if toolCall, ok := payload["toolCall"].(map[string]any); ok {
		isNativeToolCall = true
		toolName, _ = toolCall["name"].(string)
		toolInput, _ = toolCall["args"].(map[string]any)
	} else {
		toolName, _ = payload["tool_name"].(string)
		toolInput, _ = payload["tool_input"].(map[string]any)
	}
	switch toolName {
	case "Bash", "PowerShell", "run_command", "exec_command", "shell_command":
		var cmdText string
		if toolName == "run_command" {
			cmdText, _ = toolInput["CommandLine"].(string)
			if cmdText == "" && !isNativeToolCall {
				cmdText, _ = toolInput["command"].(string)
			}
		} else {
			cmdText, _ = toolInput["command"].(string)
			if cmdText == "" && !isNativeToolCall {
				cmdText, _ = toolInput["CommandLine"].(string)
			}
		}
		if v := policy.CheckShellCommand(cmdText); v.Blocked {
			return map[string]any{"decision": "deny", "reason": v.Reason}, true
		}
		if v := policy.CheckGitHubMergeCommand(cmdText); v.Blocked {
			return map[string]any{"decision": "deny", "reason": v.Reason}, true
		}
		if !isNativeToolCall && !policy.NeedsPythonBashDispatcher(cmdText) {
			return map[string]any{"decision": "allow"}, true
		}
	case "Read", "view_file":
		var filePath string
		if toolName == "view_file" {
			filePath, _ = toolInput["AbsolutePath"].(string)
			if filePath == "" && !isNativeToolCall {
				filePath, _ = toolInput["file_path"].(string)
			}
		} else {
			filePath, _ = toolInput["file_path"].(string)
			if filePath == "" && !isNativeToolCall {
				filePath, _ = toolInput["AbsolutePath"].(string)
			}
		}
		if v := policy.CheckImageRead(filePath); v.Blocked {
			return map[string]any{"decision": "deny", "reason": v.Reason}, true
		}
		if !isNativeToolCall {
			return map[string]any{"decision": "allow"}, true
		}
	}
	return nil, false
}

func isManagedAntigravityBridgeArgs(bridgeArgs []string) bool {
	return len(bridgeArgs) == 6 &&
		slices.Equal(bridgeArgs[:3], []string{"--event", "PreToolUse", "--scope"}) &&
		(bridgeArgs[3] == bridge.ScopeGlobal || bridgeArgs[3] == bridge.ScopeAll) &&
		bridgeArgs[4] == "--claude-home"
}
