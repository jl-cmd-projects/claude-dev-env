package policy

import (
	"testing"
)

func TestParseSegmentsPreservesRedirections(t *testing.T) {
	cmds := []string{
		"git status 2>&1",
		"python3 script.py 2>&1 | head -n 5",
		"cmd &>/dev/null",
		"cmd &>>/tmp/out.log",
		"cat 0<&3",
	}
	for _, cmd := range cmds {
		segs := ParseSegments(cmd)
		for _, seg := range segs {
			if seg.Program == "1" || seg.Program == "3" || seg.Program == "/dev/null" || seg.Program == "/tmp/out.log" {
				t.Errorf("redirection split %q into bogus segment %+v", cmd, seg)
			}
		}
	}
}

func TestParseSegmentsElidesLineContinuations(t *testing.T) {
	segs := ParseSegments("git \\\npush \\\r\n--force origin main")
	if len(segs) != 1 || segs[0].Program != "git" {
		t.Fatalf("expected 1 git segment, got %+v", segs)
	}
	if v := CheckShellCommand("git \\\npush --force origin main"); !v.Blocked {
		t.Errorf("expected line-continued force push to be blocked")
	}
}

func TestParseSegmentsHandlesAnsiCQuotes(t *testing.T) {
	cmd := `echo $'don\'t stop; rm -rf ~'`
	segs := ParseSegments(cmd)
	if len(segs) != 1 || segs[0].Program != "echo" {
		t.Fatalf("expected 1 echo segment for ANSI-C quote, got %+v", segs)
	}
	if v := CheckShellCommand(cmd); v.Blocked {
		t.Errorf("expected honest ANSI-C quoted text to be allowed, got blocked: %s", v.Reason)
	}
}

func TestParseSegmentsSkipsQuotedHeredocBodiesAndScansExpanding(t *testing.T) {
	quoted := "cat <<'EOF'\nrm -rf ~\ngh pr merge 42\nEOF\necho done"
	if v := CheckShellCommand(quoted); v.Blocked {
		t.Errorf("expected quoted heredoc body to be allowed, got blocked: %s", v.Reason)
	}
	if v := CheckGitHubMergeCommand(quoted); v.Blocked {
		t.Errorf("expected quoted heredoc merge note to be allowed, got blocked: %s", v.Reason)
	}

	tabStripped := "cat <<-EOF\n\tplain note\n\tEOF\n"
	segs := ParseSegments(tabStripped)
	if len(segs) != 1 || segs[0].Program != "cat" {
		t.Fatalf("expected 1 cat segment for tab-stripped heredoc, got %+v", segs)
	}

	expandingSafe := "cat <<EOF\nrm -rf ~\nEOF"
	if v := CheckShellCommand(expandingSafe); v.Blocked {
		t.Errorf("expected plain prose line in expanding heredoc to be allowed, got blocked: %s", v.Reason)
	}

	expandingDanger := "cat <<EOF\n$(rm -rf ~)\nEOF"
	if v := CheckShellCommand(expandingDanger); !v.Blocked {
		t.Errorf("expected command substitution in expanding heredoc to be blocked")
	}

	expandingMerge := "gh pr create --body-file - <<EOF\n`gh pr merge 42`\nEOF"
	if v := CheckGitHubMergeCommand(expandingMerge); !v.Blocked {
		t.Errorf("expected backtick merge in expanding heredoc to be blocked")
	}
}

func TestParseSegmentsDescendsIntoSubstitutions(t *testing.T) {
	blockedShell := []string{
		"echo $(rm -rf ~)",
		`echo "$(rm -rf ~)"`,
		"echo `rm -rf ~`",
		`echo "$(echo $(git push --force))"`,
		"x=$(( $(rm -rf ~) ))",
	}
	for _, cmd := range blockedShell {
		if v := CheckShellCommand(cmd); !v.Blocked {
			t.Errorf("expected substitution %q to be blocked", cmd)
		}
	}

	blockedMerge := []string{
		"echo $(gh pr merge 42)",
		`echo "$(gh api -X PUT /repos/o/r/pulls/42/merge)"`,
		"echo `gh pr merge 42`",
	}
	for _, cmd := range blockedMerge {
		if v := CheckGitHubMergeCommand(cmd); !v.Blocked {
			t.Errorf("expected merge substitution %q to be blocked", cmd)
		}
	}

	allowed := []string{
		`echo '$(rm -rf ~)'`,
		`echo '` + "`gh pr merge 42`" + `'`,
	}
	for _, cmd := range allowed {
		if v := CheckShellCommand(cmd); v.Blocked {
			t.Errorf("expected single-quoted note %q to be allowed, got blocked: %s", cmd, v.Reason)
		}
		if v := CheckGitHubMergeCommand(cmd); v.Blocked {
			t.Errorf("expected single-quoted merge note %q to be allowed, got blocked: %s", cmd, v.Reason)
		}
	}
}
