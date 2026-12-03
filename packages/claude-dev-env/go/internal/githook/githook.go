package githook

import (
	"bufio"
	"fmt"
	"io"
	"net/url"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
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

func Run(hookName string, cwd string, hooksDir string, pythonExe string, stdin io.Reader, stdout io.Writer, stderr io.Writer) int {
	if hookName == "pre-push" {
		rawStdin, err := io.ReadAll(stdin)
		if err == nil {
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
	}
	if !IsTargetRepository(cwd) {
		return 0
	}
	noticeScript := filepath.Join(hooksDir, "git-hooks", "verification_notice.py")
	if _, err := os.Stat(noticeScript); err != nil {
		return 0
	}
	args := []string{noticeScript}
	switch hookName {
	case "pre-commit":
		args = append(args, "--event", NoticeEventCommit, "--notice-only", "--repo", cwd)
	case "post-commit":
		args = append(args, "--event", NoticeEventCommit, "--repo", cwd)
	case "pre-push":
		args = append(args, "--event", NoticeEventPush, "--repo", cwd)
	default:
		return 0
	}
	cmd := exec.Command(pythonExe, args...)
	cmd.Dir = cwd
	cmd.Stdout = stdout
	cmd.Stderr = stderr
	_ = cmd.Run()
	return 0
}
