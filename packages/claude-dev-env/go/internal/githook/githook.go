package githook

import (
	"bufio"
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"syscall"
	"time"
)

var (
	gitMetadataTimeout        = 15 * time.Second
	cleanupPushGateTimeout    = 60 * time.Second
	verificationNoticeTimeout = 15 * time.Second
)

const (
	TargetRepoEnvVar  = "CLAUDE_VERIFICATION_TARGET_REPOSITORY"
	NoticeEventCommit = "commit"
	NoticeEventPush   = "push"
	ProtectedMain     = "main"
	ProtectedMaster   = "master"
	LocalBranchPrefix = "refs/heads/"
	ZeroHexChar       = "0"
	GitDirName        = ".git"
	GitDirFilePrefix  = "gitdir:"
	ChainStackEnvVar  = "CDE_GIT_HOOK_CHAIN_STACK"
	RepoHooksDirName  = ".githooks"
	ChainOptInKey     = "cde.chainRepoHooks"
)

func SupportsNativePushInput(payload []byte) bool {
	if len(payload) >= bufio.MaxScanTokenSize {
		return false
	}
	for _, character := range payload {
		if character == '\'' || character > '~' || (character < ' ' && character != '\n' && character != '\r' && character != '\t') {
			return false
		}
	}
	return 1 == 1
}

func FindProtectedBranchPushViolation(stdinText string) (string, string, bool) {
	scanner := bufio.NewScanner(strings.NewReader(stdinText))
	for scanner.Scan() {
		fields := strings.Fields(scanner.Text())
		if len(fields) < 4 {
			continue
		}
		localRef := fields[0]
		localSHA := fields[1]
		remoteRef := fields[2]
		if strings.Trim(localSHA, ZeroHexChar) == "" {
			continue
		}
		localBranch := strings.TrimPrefix(localRef, LocalBranchPrefix)
		remoteBranch := strings.TrimPrefix(remoteRef, LocalBranchPrefix)
		if (remoteBranch == ProtectedMain || remoteBranch == ProtectedMaster) && localBranch != remoteBranch {
			return localBranch, remoteBranch, 1 == 1
		}
	}
	return "", "", false
}

func NormalizeRepositoryRemote(remoteURL string) string {
	trimmed := strings.TrimRight(strings.TrimSpace(remoteURL), "/")
	if trimmed == "" {
		return ""
	}
	remotePath := extractRemotePath(trimmed)
	rawParts := strings.Split(remotePath, "/")
	parts := make([]string, 0, len(rawParts))
	for _, p := range rawParts {
		if p != "" {
			parts = append(parts, p)
		}
	}
	if len(parts) < 2 {
		return ""
	}
	owner := parts[len(parts)-2]
	repo := strings.TrimSuffix(parts[len(parts)-1], GitDirName)
	if owner == "" || repo == "" {
		return ""
	}
	return strings.ToLower(owner + "/" + repo)
}

func extractRemotePath(remoteURL string) string {
	if strings.Contains(remoteURL, "://") {
		parsed, err := url.Parse(remoteURL)
		if err == nil {
			return parsed.Path
		}
	}
	if strings.Contains(remoteURL, "@") && strings.Contains(remoteURL, ":") {
		idx := strings.LastIndex(remoteURL, ":")
		return remoteURL[idx+1:]
	}
	return remoteURL
}

func ResolveGitDirs(startDir string) (string, string, string, bool) {
	dir, err := filepath.Abs(startDir)
	if err != nil {
		return "", "", "", false
	}
	for {
		dotGit := filepath.Join(dir, GitDirName)
		info, statErr := os.Stat(dotGit)
		if statErr == nil {
			if info.IsDir() {
				return dir, dotGit, dotGit, 1 == 1
			}
			data, readErr := os.ReadFile(dotGit)
			if readErr != nil {
				return "", "", "", false
			}
			line := strings.TrimSpace(string(data))
			if !strings.HasPrefix(strings.ToLower(line), GitDirFilePrefix) {
				return "", "", "", false
			}
			gitDir := strings.TrimSpace(line[len(GitDirFilePrefix):])
			if !filepath.IsAbs(gitDir) {
				gitDir = filepath.Join(dir, gitDir)
			}
			gitDir = filepath.Clean(gitDir)
			commonDir := gitDir
			commonBytes, commonErr := os.ReadFile(filepath.Join(gitDir, "commondir"))
			if commonErr == nil {
				relCommon := strings.TrimSpace(string(commonBytes))
				if relCommon != "" {
					if filepath.IsAbs(relCommon) {
						commonDir = filepath.Clean(relCommon)
					} else {
						commonDir = filepath.Clean(filepath.Join(gitDir, relCommon))
					}
				}
			}
			return dir, gitDir, commonDir, 1 == 1
		}
		parent := filepath.Dir(dir)
		if parent == dir {
			return "", "", "", false
		}
		dir = parent
	}
}

func ReadOriginRemoteURL(commonDir string) string {
	data, err := os.ReadFile(filepath.Join(commonDir, "config"))
	if err != nil {
		return ""
	}
	inOrigin := false
	scanner := bufio.NewScanner(strings.NewReader(string(data)))
	for scanner.Scan() {
		line := strings.TrimSpace(scanner.Text())
		if line == "" || strings.HasPrefix(line, "#") || strings.HasPrefix(line, ";") {
			continue
		}
		if strings.HasPrefix(line, "[") && strings.HasSuffix(line, "]") {
			section := strings.TrimSpace(line[1 : len(line)-1])
			inOrigin = section == `remote "origin"`
			continue
		}
		if !inOrigin {
			continue
		}
		eq := strings.Index(line, "=")
		if eq < 0 {
			continue
		}
		key := strings.ToLower(strings.TrimSpace(line[:eq]))
		if key == "url" {
			return strings.TrimSpace(line[eq+1:])
		}
	}
	return ""
}

func ReadHeadCommit(gitDir string, commonDir string) string {
	data, err := os.ReadFile(filepath.Join(gitDir, "HEAD"))
	if err != nil {
		return ""
	}
	headText := strings.TrimSpace(string(data))
	if !strings.HasPrefix(headText, "ref:") {
		if len(headText) == 40 {
			return headText
		}
		return ""
	}
	refName := strings.TrimSpace(strings.TrimPrefix(headText, "ref:"))
	for _, base := range []string{gitDir, commonDir} {
		refBytes, refErr := os.ReadFile(filepath.Join(base, filepath.FromSlash(refName)))
		if refErr == nil {
			sha := strings.TrimSpace(string(refBytes))
			if len(sha) == 40 {
				return sha
			}
		}
	}
	packedBytes, packedErr := os.ReadFile(filepath.Join(commonDir, "packed-refs"))
	if packedErr == nil {
		scanner := bufio.NewScanner(strings.NewReader(string(packedBytes)))
		for scanner.Scan() {
			line := strings.TrimSpace(scanner.Text())
			if line == "" || strings.HasPrefix(line, "#") || strings.HasPrefix(line, "^") {
				continue
			}
			fields := strings.Fields(line)
			if len(fields) >= 2 && fields[1] == refName {
				return fields[0]
			}
		}
	}
	return ""
}

func IsTargetRepository(cwd string) bool {
	configured := strings.TrimSpace(os.Getenv(TargetRepoEnvVar))
	if configured == "" {
		return false
	}
	_, gitDir, commonDir, ok := ResolveGitDirs(cwd)
	if !ok {
		return false
	}
	remoteURL := ReadOriginRemoteURL(commonDir)
	normalized := NormalizeRepositoryRemote(remoteURL)
	if normalized == "" || !strings.EqualFold(normalized, configured) {
		return false
	}
	return ReadHeadCommit(gitDir, commonDir) != ""
}

func resolveHookPath(rawPath string) string {
	if rawPath == "" {
		return ""
	}
	absPath, err := filepath.Abs(rawPath)
	if err != nil {
		return filepath.Clean(rawPath)
	}
	evaluated, evalErr := filepath.EvalSymlinks(absPath)
	if evalErr != nil {
		return absPath
	}
	return evaluated
}

func sameHookPath(left, right string) bool {
	if left == "" || right == "" {
		return false
	}
	if runtime.GOOS == "windows" {
		return strings.EqualFold(filepath.Clean(left), filepath.Clean(right))
	}
	return filepath.Clean(left) == filepath.Clean(right)
}

func hookPathInChainStack(target, stackValue string) bool {
	resolvedTarget := resolveHookPath(target)
	for _, entry := range filepath.SplitList(stackValue) {
		if sameHookPath(resolveHookPath(entry), resolvedTarget) {
			return true
		}
	}
	return false
}

func gitHooksScriptPath(hooksDir string, selfShimPath string, scriptName string) string {
	if selfShimPath != "" {
		return filepath.Join(filepath.Dir(resolveHookPath(selfShimPath)), scriptName)
	}
	return filepath.Join(hooksDir, "git-hooks", scriptName)
}

func fileIsNativeExecutable(filePath string) bool {
	handle, err := os.Open(filePath)
	if err != nil {
		return false
	}
	defer handle.Close()
	header := make([]byte, 2)
	count, readErr := handle.Read(header)
	return readErr == nil && count == 2 && header[0] == 'M' && header[1] == 'Z'
}

func appendChainStack(baseEnv []string, resolvedSelf string, resolvedCandidate string) []string {
	prefix := ChainStackEnvVar + "="
	existing := os.Getenv(ChainStackEnvVar)
	parts := make([]string, 0, 4)
	for _, entry := range filepath.SplitList(existing) {
		if entry != "" {
			parts = append(parts, entry)
		}
	}
	if resolvedSelf != "" {
		parts = append(parts, resolvedSelf)
	}
	parts = append(parts, resolvedCandidate)
	updatedValue := strings.Join(parts, string(os.PathListSeparator))
	filtered := make([]string, 0, len(baseEnv)+1)
	for _, item := range baseEnv {
		if !(len(item) >= len(prefix) && (item[:len(prefix)] == prefix || (runtime.GOOS == "windows" && strings.EqualFold(item[:len(prefix)], prefix)))) {
			filtered = append(filtered, item)
		}
	}
	return append(filtered, prefix+updatedValue)
}

func repositoryTopLevel(cwd string) string {
	ctx, cancel := context.WithTimeout(context.Background(), gitMetadataTimeout)
	defer cancel()
	cmd := exec.CommandContext(ctx, "git", "rev-parse", "--show-toplevel")
	cmd.Dir = cwd
	cmd.WaitDelay = time.Second
	output, err := cmd.Output()
	if err != nil {
		return ""
	}
	return strings.TrimSpace(string(output))
}

func repositoryOptedIntoHookChain(cwd string) bool {
	ctx, cancel := context.WithTimeout(context.Background(), gitMetadataTimeout)
	defer cancel()
	cmd := exec.CommandContext(ctx, "git", "config", "--local", "--type=bool", "--get", ChainOptInKey)
	cmd.Dir = cwd
	cmd.WaitDelay = time.Second
	output, err := cmd.Output()
	return err == nil && strings.TrimSpace(string(output)) == "true"
}

func chainRepositoryHook(
	hookName string,
	cwd string,
	selfShimPath string,
	hookArgs []string,
	stdin io.Reader,
	stdout io.Writer,
	stderr io.Writer,
) int {
	if !repositoryOptedIntoHookChain(cwd) {
		return 0
	}
	repoRoot := repositoryTopLevel(cwd)
	if repoRoot == "" {
		return 0
	}
	candidate := filepath.Join(repoRoot, RepoHooksDirName, hookName)
	info, statErr := os.Stat(candidate)
	if statErr != nil || info.IsDir() {
		return 0
	}
	if runtime.GOOS != "windows" && info.Mode()&0o111 == 0 {
		return 0
	}
	resolvedCandidate := resolveHookPath(candidate)
	resolvedSelf := resolveHookPath(selfShimPath)
	if sameHookPath(resolvedCandidate, resolvedSelf) {
		return 0
	}
	if hookPathInChainStack(resolvedCandidate, os.Getenv(ChainStackEnvVar)) {
		return 0
	}
	commandLine := append([]string{candidate}, hookArgs...)
	if runtime.GOOS == "windows" && !fileIsNativeExecutable(candidate) {
		commandLine = shebangHonoringShellCommand(commandLine)
	}
	environment := appendChainStack(os.Environ(), resolvedSelf, resolvedCandidate)
	err := runChainedCommand(commandLine, cwd, environment, stdin, stdout, stderr)
	if errors.Is(err, syscall.ENOEXEC) && commandLine[0] != "sh" {
		err = runChainedCommand(append([]string{"sh"}, commandLine...), cwd, environment, stdin, stdout, stderr)
	}
	return chainedExitCode(hookName, err, stderr)
}

const shebangHonoringExecScript = `exec "$0" "$@"`

func shebangHonoringShellCommand(commandLine []string) []string {
	return append([]string{"sh", "-c", shebangHonoringExecScript}, commandLine...)
}

func runChainedCommand(commandLine []string, cwd string, environment []string, stdin io.Reader, stdout io.Writer, stderr io.Writer) error {
	cmd := exec.Command(commandLine[0], commandLine[1:]...)
	cmd.Dir = cwd
	cmd.Env = environment
	cmd.Stdin = stdin
	cmd.Stdout = stdout
	cmd.Stderr = stderr
	return cmd.Run()
}

func chainedExitCode(hookName string, err error, stderr io.Writer) int {
	if err == nil {
		return 0
	}
	var exitErr *exec.ExitError
	if errors.As(err, &exitErr) {
		if exitErr.ExitCode() >= 0 {
			return exitErr.ExitCode()
		}
		fmt.Fprintf(stderr, "claude-dev-env: chained repository hook %s ended by a signal: %v\n", hookName, err)
		return 1
	}
	fmt.Fprintf(stderr, "claude-dev-env: chained repository hook %s failed to start: %v\n", hookName, err)
	return 126
}

func Run(hookName string, cwd string, hooksDir string, pythonExe string, stdin io.Reader, stdout io.Writer, stderr io.Writer) int {
	return RunWithArgs(hookName, cwd, hooksDir, pythonExe, "", nil, stdin, stdout, stderr)
}

func RunWithArgs(
	hookName string,
	cwd string,
	hooksDir string,
	pythonExe string,
	selfShimPath string,
	hookArgs []string,
	stdin io.Reader,
	stdout io.Writer,
	stderr io.Writer,
) int {
	return RunWithPython(hookName, cwd, hooksDir, pythonExe, nil, selfShimPath, hookArgs, stdin, stdout, stderr)
}

func RunWithPython(hookName, cwd, hooksDir, pythonExe string, pythonPrefixArgs []string, selfShimPath string, hookArgs []string, stdin io.Reader, stdout, stderr io.Writer) int {
	if hookPathInChainStack(selfShimPath, os.Getenv(ChainStackEnvVar)) {
		return 0
	}
	chainedStdin := stdin
	var rawPrePushStdin []byte
	if hookName == "pre-push" {
		rawStdin, err := io.ReadAll(stdin)
		if err != nil {
			fmt.Fprintf(stderr, "claude-dev-env: failed to read pre-push stdin: %v\n", err)
			return 1
		}
		rawPrePushStdin = rawStdin
		chainedStdin = bytes.NewReader(rawStdin)
		if localBranch, remoteBranch, violated := FindProtectedBranchPushViolation(string(rawStdin)); violated {
			lineEnding := "\n"
			if runtime.GOOS == "windows" {
				lineEnding = "\r\n"
			}
			fmt.Fprintf(
				stderr,
				"Advisory: push would send local branch '%s' to protected remote branch '%s'. The native hook permits the push.%s",
				localBranch,
				remoteBranch,
				lineEnding,
			)
		}
	}
	if IsTargetRepository(cwd) {
		runVerificationNotice(hookName, cwd, hooksDir, selfShimPath, pythonExe, pythonPrefixArgs, stdout, stderr)
	}
	if hookName == "pre-push" {
		if cleanupExitCode := runCleanupPushGate(cwd, hooksDir, selfShimPath, pythonExe, pythonPrefixArgs, hookArgs, rawPrePushStdin, stdout, stderr); cleanupExitCode != 0 {
			return cleanupExitCode
		}
	}
	return chainRepositoryHook(hookName, cwd, selfShimPath, hookArgs, chainedStdin, stdout, stderr)
}

func runCleanupPushGate(
	cwd string,
	hooksDir string,
	selfShimPath string,
	pythonExe string,
	pythonPrefixArgs []string,
	hookArgs []string,
	rawStdin []byte,
	stdout io.Writer,
	stderr io.Writer,
) int {
	gateScript := gitHooksScriptPath(hooksDir, selfShimPath, "cleanup_push_gate.py")
	if _, err := os.Stat(gateScript); err != nil {
		fmt.Fprintf(stderr, "claude-dev-env: cleanup push gate missing at %s (%v)\n", gateScript, err)
		return 1
	}
	args := append(append([]string{}, pythonPrefixArgs...), gateScript, "check", "--stdin")
	if len(hookArgs) > 0 && strings.TrimSpace(hookArgs[0]) != "" {
		args = append(args, "--remote", hookArgs[0])
	}
	ctx, cancel := context.WithTimeout(context.Background(), cleanupPushGateTimeout)
	defer cancel()
	cmd := exec.CommandContext(ctx, pythonExe, args...)
	cmd.Dir = cwd
	cmd.WaitDelay = time.Second
	cmd.Stdin = bytes.NewReader(rawStdin)
	cmd.Stdout = stdout
	cmd.Stderr = stderr
	if err := cmd.Run(); err != nil {
		if errors.Is(ctx.Err(), context.DeadlineExceeded) {
			fmt.Fprintf(stderr, "claude-dev-env: cleanup push gate timed out after %s\n", cleanupPushGateTimeout)
			return 1
		}
		var exitErr *exec.ExitError
		if errors.As(err, &exitErr) && exitErr.ExitCode() >= 0 {
			return exitErr.ExitCode()
		}
		fmt.Fprintf(stderr, "claude-dev-env: cleanup push gate failed to run: %v\n", err)
		return 1
	}
	return 0
}

func runVerificationNotice(hookName string, cwd string, hooksDir string, selfShimPath string, pythonExe string, pythonPrefixArgs []string, stdout io.Writer, stderr io.Writer) {
	noticeScript := gitHooksScriptPath(hooksDir, selfShimPath, "verification_notice.py")
	if _, err := os.Stat(noticeScript); err != nil {
		return
	}
	args := append(append([]string{}, pythonPrefixArgs...), noticeScript)
	switch hookName {
	case "pre-commit":
		args = append(args, "--event", NoticeEventCommit, "--notice-only", "--repo", cwd)
	case "post-commit":
		args = append(args, "--event", NoticeEventCommit, "--repo", cwd)
	case "pre-push":
		args = append(args, "--event", NoticeEventPush, "--repo", cwd)
	default:
		return
	}
	ctx, cancel := context.WithTimeout(context.Background(), verificationNoticeTimeout)
	defer cancel()
	cmd := exec.CommandContext(ctx, pythonExe, args...)
	cmd.Dir = cwd
	cmd.WaitDelay = time.Second
	cmd.Stdout = stdout
	cmd.Stderr = stderr
	_ = cmd.Run()
}
