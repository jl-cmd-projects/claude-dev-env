package policy

import (
	"encoding/base64"
	"regexp"
	"strings"
)

var (
	reMergeAPIEndpoint = regexp.MustCompile(`(?i)(/repos/[^/\s'"]+/[^/\s'"]+/(pulls/\d+/merge|merges)\b|mergepullrequest\b|enablepullrequestautomerge\b|enqueuepullrequest\b)`)
	reBase64Payload    = regexp.MustCompile(`[A-Za-z0-9+/]{16,}={0,2}`)
)

func CheckGitHubMergeCommand(command string) Verdict {
	segments, exceeded := ParseSegmentsChecked(command)
	if exceeded {
		return Verdict{
			Blocked: true,
			Rule:    "parse_limit",
			Reason:  "Blocked command that exceeded shell parser nesting or step limit",
		}
	}
	if v := checkSegmentsForMerge(segments); v.Blocked {
		return v
	}
	for _, decoded := range decodeAllPipedBase64(command) {
		decodedSegs, decodedExceeded := ParseSegmentsChecked(decoded)
		if decodedExceeded {
			return Verdict{
				Blocked: true,
				Rule:    "parse_limit",
				Reason:  "Blocked decoded command that exceeded shell parser nesting or step limit",
			}
		}
		if v := checkSegmentsForMerge(decodedSegs); v.Blocked {
			return v
		}
		if v := CheckShellCommand(decoded); v.Blocked {
			return v
		}
	}
	return Verdict{}
}

func checkSegmentsForMerge(segments []Segment) Verdict {
	for _, seg := range segments {
		switch seg.Program {
		case "gh":
			if isGhMergeInvocation(seg.Args) {
				return Verdict{
					Blocked: true,
					Rule:    "gh_merge_gate",
					Reason:  "Blocked GitHub merge command: route merges through the cde-hooks GitHub broker with review approval",
				}
			}
		case "curl", "wget", "http", "xh":
			joined := strings.Join(seg.Args, " ")
			if reMergeAPIEndpoint.MatchString(joined) {
				return Verdict{
					Blocked: true,
					Rule:    "gh_merge_gate",
					Reason:  "Blocked direct HTTP GitHub merge call: route merges through the cde-hooks GitHub broker",
				}
			}
		case "invoke-restmethod", "irm", "invoke-webrequest", "iwr":
			joined := strings.Join(seg.Args, " ")
			if reMergeAPIEndpoint.MatchString(joined) {
				return Verdict{
					Blocked: true,
					Rule:    "gh_merge_gate",
					Reason:  "Blocked PowerShell GitHub merge call: route merges through the cde-hooks GitHub broker",
				}
			}
		case "python", "python3", "py", "node", "deno", "bun", "ruby", "perl":
			joined := strings.Join(seg.Args, " ")
			if reMergeAPIEndpoint.MatchString(joined) || containsObfuscatedMerge(joined) {
				return Verdict{
					Blocked: true,
					Rule:    "gh_merge_gate",
					Reason:  "Blocked scripted GitHub merge call: route merges through the cde-hooks GitHub broker",
				}
			}
		}
	}
	return Verdict{}
}

func isGhValueFlag(arg string) bool {
	switch arg {
	case "-R", "--repo", "-H", "--hostname", "--header",
		"-X", "--method", "-f", "-F", "--field", "--raw-field",
		"-q", "--jq", "-t", "--template", "--input", "--cache", "--preview":
		return true
	}
	return false
}

func isGhMergeInvocation(args []string) bool {
	var positional []string
	skipNext := false
	for _, a := range args {
		if skipNext {
			skipNext = false
			continue
		}
		if isGhValueFlag(a) {
			skipNext = true
			continue
		}
		if strings.HasPrefix(a, "-") {
			continue
		}
		positional = append(positional, strings.ToLower(a))
	}
	if len(positional) >= 2 && positional[0] == "pr" && positional[1] == "merge" {
		return true
	}
	if len(positional) >= 1 && positional[0] == "api" {
		joined := strings.Join(args, " ")
		if reMergeAPIEndpoint.MatchString(joined) {
			return true
		}
	}
	return false
}

func containsObfuscatedMerge(text string) bool {
	compact := strings.ToLower(strings.NewReplacer(`"`, "", `'`, "", "+", "", " ", "", "\t", "").Replace(text))
	return strings.Contains(compact, "/pulls/") && strings.Contains(compact, "/merge") ||
		strings.Contains(compact, "mergepullrequest") ||
		strings.Contains(compact, "enablepullrequestautomerge") ||
		strings.Contains(compact, "enqueuepullrequest")
}

func decodeAllPipedBase64(command string) []string {
	lower := strings.ToLower(command)
	if !strings.Contains(lower, "base64") {
		return nil
	}
	matches := reBase64Payload.FindAllString(command, -1)
	var out []string
	for _, m := range matches {
		decoded, err := base64.StdEncoding.DecodeString(m)
		if err != nil {
			decoded, err = base64.RawStdEncoding.DecodeString(m)
		}
		if err == nil && len(decoded) > 4 {
			out = append(out, string(decoded))
		}
	}
	return out
}

func NeedsPythonBashDispatcher(command string) bool {
	segments := ParseSegments(command)
	for _, seg := range segments {
		switch seg.Program {
		case "gh", "pele", "npx", "claude", "python", "python3", "py", "node":
			return true
		case "git":
			for _, a := range seg.Args {
				if a == "-C" || a == "--git-dir" || a == "--work-tree" || a == "-c" || strings.HasPrefix(a, "-") {
					continue
				}
				switch a {
				case "push", "merge", "rebase", "reset", "checkout", "switch", "worktree":
					return true
				}
				break
			}
		}
	}
	return false
}
