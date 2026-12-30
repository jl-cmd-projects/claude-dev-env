package policy

import (
	"os"
	"path/filepath"
	"strings"
)

type Verdict struct {
	Blocked bool
	Rule    string
	Reason  string
}

func CheckShellCommand(command string) Verdict {
	segments, exceeded := ParseSegmentsChecked(command)
	if exceeded {
		return Verdict{
			Blocked: true,
			Rule:    "parse_limit",
			Reason:  "Blocked command that exceeded shell parser nesting or step limit",
		}
	}
	homeDir, _ := os.UserHomeDir()
	normHome := normalizeTargetPath(homeDir)

	for _, seg := range segments {
		if v := checkHomeOrRootDeletion(seg, normHome); v.Blocked {
			return v
		}
		if len(seg.PipedArgs) > 0 && seg.Program == "rm" {
			expanded := make([]string, 0, len(seg.Args)+len(seg.PipedArgs))
			replacedPlaceholder := false
			if seg.XargsReplace != "" {
				for _, a := range seg.Args {
					if strings.Contains(a, seg.XargsReplace) {
						replacedPlaceholder = true
						for _, pa := range seg.PipedArgs {
							expanded = append(expanded, strings.ReplaceAll(a, seg.XargsReplace, pa))
						}
						continue
					}
					expanded = append(expanded, a)
				}
			} else {
				expanded = append(expanded, seg.Args...)
				expanded = append(expanded, seg.PipedArgs...)
				replacedPlaceholder = true
			}
			if replacedPlaceholder {
				if v := checkHomeOrRootDeletion(Segment{Program: seg.Program, Args: expanded}, normHome); v.Blocked {
					return v
				}
			}
		}
		if v := checkForcePush(seg); v.Blocked {
			return v
		}
		if v := checkInlineDestructiveRuntime(seg); v.Blocked {
			return v
		}
	}
	return Verdict{}
}

func normalizeTargetPath(p string) string {
	s := strings.TrimSpace(p)
	s = strings.Trim(s, `"'`)
	s = strings.ReplaceAll(s, `\`, "/")
	for len(s) > 1 && strings.HasSuffix(s, "/") {
		s = strings.TrimSuffix(s, "/")
	}
	return strings.ToLower(s)
}

func isDangerousDeletionTarget(raw string, normHome string) bool {
	norm := normalizeTargetPath(raw)
	if norm == "" {
		return false
	}
	exactDangerous := []string{
		"~",
		"$home",
		"${home}",
		"$env:userprofile",
		"$env:home",
		"%userprofile%",
		"%homepath%",
		"/",
		"/*",
		"c:",
		"c:/",
		"c:/*",
	}
	for _, d := range exactDangerous {
		if norm == d {
			return true
		}
	}
	if normHome != "" && (norm == normHome || norm == normHome+"/*") {
		return true
	}
	if strings.HasPrefix(norm, "/home/") && strings.Count(norm, "/") == 2 {
		return true
	}
	if strings.HasPrefix(norm, "/users/") && strings.Count(norm, "/") == 2 {
		return true
	}
	if strings.HasPrefix(norm, "c:/users/") && strings.Count(norm, "/") == 2 {
		return true
	}
	return false
}

func checkHomeOrRootDeletion(seg Segment, normHome string) Verdict {
	switch seg.Program {
	case "rm":
		recursive := false
		var targets []string
		for _, a := range seg.Args {
			if strings.HasPrefix(a, "-") && a != "-" && a != "--" {
				lower := strings.ToLower(a)
				if lower == "--recursive" || (!strings.HasPrefix(lower, "--") && strings.Contains(lower, "r")) {
					recursive = true
				}
				continue
			}
			if a != "--" {
				targets = append(targets, a)
			}
		}
		if recursive {
			for _, t := range targets {
				if isDangerousDeletionTarget(t, normHome) {
					return Verdict{
						Blocked: true,
						Rule:    "destructive_delete",
						Reason:  "Blocked recursive deletion of home or root directory: " + t,
					}
				}
			}
		}
	case "remove-item", "ri", "del", "erase", "rd", "rmdir":
		recursive := false
		var targets []string
		for _, a := range seg.Args {
			lower := strings.ToLower(a)
			if lower == "-recurse" || lower == "-r" || lower == "/s" || lower == "/q" {
				if lower != "/q" {
					recursive = true
				}
				continue
			}
			if strings.HasPrefix(a, "-") || strings.HasPrefix(a, "/") {
				continue
			}
			targets = append(targets, a)
		}
		if recursive {
			for _, t := range targets {
				if isDangerousDeletionTarget(t, normHome) {
					return Verdict{
						Blocked: true,
						Rule:    "destructive_delete",
						Reason:  "Blocked recursive deletion of home or root directory: " + t,
					}
				}
			}
		}
	}
	return Verdict{}
}

func checkForcePush(seg Segment) Verdict {
	if seg.Program != "git" {
		return Verdict{}
	}
	subIdx := -1
	for i := 0; i < len(seg.Args); i++ {
		a := seg.Args[i]
		if a == "-C" || a == "--git-dir" || a == "--work-tree" || a == "-c" {
			i++
			continue
		}
		if strings.HasPrefix(a, "-") {
			continue
		}
		subIdx = i
		break
	}
	if subIdx < 0 || seg.Args[subIdx] != "push" {
		return Verdict{}
	}
	for _, a := range seg.Args[subIdx+1:] {
		if a == "-f" || a == "--force" || a == "--mirror" ||
			strings.HasPrefix(a, "--force-with-lease") ||
			strings.HasPrefix(a, "--force-if-includes") {
			return Verdict{
				Blocked: true,
				Rule:    "force_push",
				Reason:  "Blocked git force push: " + a,
			}
		}
		if !strings.HasPrefix(a, "-") && strings.HasPrefix(a, "+") && len(a) > 1 {
			return Verdict{
				Blocked: true,
				Rule:    "force_push",
				Reason:  "Blocked forced refspec git push: " + a,
			}
		}
	}
	return Verdict{}
}

func checkInlineDestructiveRuntime(seg Segment) Verdict {
	switch seg.Program {
	case "python", "python3", "py":
		code := extractFlagArg(seg.Args, "-c")
		if code != "" {
			lower := strings.ToLower(code)
			if strings.Contains(lower, "rmtree") &&
				(strings.Contains(lower, "home()") ||
					strings.Contains(lower, "expanduser(\"~") ||
					strings.Contains(lower, "expanduser('~") ||
					strings.Contains(lower, "environ[\"home\"]") ||
					strings.Contains(lower, "environ['home']") ||
					strings.Contains(lower, "rmtree(\"/\"") ||
					strings.Contains(lower, "rmtree('/'")) {
				return Verdict{
					Blocked: true,
					Rule:    "destructive_delete",
					Reason:  "Blocked inline Python deletion of home or root directory",
				}
			}
		}
	case "node":
		code := extractFlagArg(seg.Args, "-e")
		if code == "" {
			code = extractFlagArg(seg.Args, "--eval")
		}
		if code != "" {
			lower := strings.ToLower(code)
			if (strings.Contains(lower, "rmsync") || strings.Contains(lower, "rmdirsync")) &&
				(strings.Contains(lower, "homedir()") ||
					strings.Contains(lower, "process.env.home") ||
					strings.Contains(lower, "process.env.userprofile")) {
				return Verdict{
					Blocked: true,
					Rule:    "destructive_delete",
					Reason:  "Blocked inline Node deletion of home directory",
				}
			}
		}
	}
	return Verdict{}
}

func extractFlagArg(args []string, flag string) string {
	for i := 0; i < len(args)-1; i++ {
		if args[i] == flag {
			return args[i+1]
		}
	}
	return ""
}

func IsBenignReadPath(path string) bool {
	if path == "" {
		return true
	}
	ext := strings.ToLower(filepath.Ext(path))
	switch ext {
	case ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".tif", ".tiff":
		return false
	default:
		return true
	}
}
