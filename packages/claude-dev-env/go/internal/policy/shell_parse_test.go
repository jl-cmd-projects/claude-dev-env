package policy

import (
	"strings"
	"testing"
	"time"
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

	escaped := []string{
		`echo \>& gh pr merge 42`,
		`echo \>& rm -rf ~`,
		`echo \<& rm -rf ~`,
	}
	for _, cmd := range escaped {
		if !CheckShellCommand(cmd).Blocked && !CheckGitHubMergeCommand(cmd).Blocked {
			t.Errorf("expected escaped redirection bypass %q to be blocked", cmd)
		}
	}
}

func TestParseSegmentsElidesLineContinuations(t *testing.T) {
	segs := ParseSegments("git \\\npush \\\r\n--force origin main")
	if len(segs) != 1 || segs[0].Program != "git" {
		t.Fatalf("expected 1 git segment, got %+v", segs)
	}
	for _, cmd := range []string{
		"git \\\npush --force origin main",
		"echo $\\\n(rm -rf ~)",
		"echo \"$\\\n(rm -rf ~)\"",
		"cat <<EOF\n$\\\n(rm -rf ~)\nEOF",
	} {
		if v := CheckShellCommand(cmd); !v.Blocked {
			t.Errorf("expected line-continued bypass %q to be blocked", cmd)
		}
	}
	for _, cmd := range []string{
		"echo $\\\n(gh pr merge 42)",
		"echo \"$\\\n(gh pr merge 42)\"",
		"cat <<EOF\n$\\\n(gh pr merge 42)\nEOF",
	} {
		if v := CheckGitHubMergeCommand(cmd); !v.Blocked {
			t.Errorf("expected line-continued merge bypass %q to be blocked", cmd)
		}
	}
}

func TestParseSegmentsHandlesAnsiCQuotesAndEscapes(t *testing.T) {
	honest := `echo $'don\'t stop; rm -rf ~'`
	segs := ParseSegments(honest)
	if len(segs) != 1 || segs[0].Program != "echo" {
		t.Fatalf("expected 1 echo segment for ANSI-C quote, got %+v", segs)
	}
	if v := CheckShellCommand(honest); v.Blocked {
		t.Errorf("expected honest ANSI-C quoted text to be allowed, got blocked: %s", v.Reason)
	}

	if v := CheckGitHubMergeCommand(`$'\x67h' pr merge 42`); !v.Blocked {
		t.Errorf("expected hex-escaped ANSI-C gh merge to be blocked")
	}
	if v := CheckGitHubMergeCommand(`$'\147h' pr merge 42`); !v.Blocked {
		t.Errorf("expected octal-escaped ANSI-C gh merge to be blocked")
	}
	if v := CheckShellCommand(`$'\x72m' -rf ~`); !v.Blocked {
		t.Errorf("expected hex-escaped ANSI-C rm to be blocked")
	}
}

func TestParseSegmentsSubshellsBraceGroupsAndArithmetic(t *testing.T) {
	blockedShell := []string{
		"echo $( (rm -rf ~) )",
		"(rm -rf ~)",
		"{ rm -rf ~; }",
		"echo $((echo a) && (rm -rf ~))",
		"((1 << 2))\nrm -rf ~",
		"if ((1 << 2)); then\nrm -rf ~\nfi",
	}
	for _, cmd := range blockedShell {
		if v := CheckShellCommand(cmd); !v.Blocked {
			t.Errorf("expected blocked shell command %q", cmd)
		}
	}

	blockedMerge := []string{
		"echo $( (gh pr merge 42) )",
		"(gh pr merge 42)",
		"{ gh pr merge 42; }",
		"echo $((echo a) && (gh pr merge 42))",
		"((1 << 2))\ngh pr merge 42",
		"if ((1 << 2)); then\ngh pr merge 42\nfi",
	}
	for _, cmd := range blockedMerge {
		if v := CheckGitHubMergeCommand(cmd); !v.Blocked {
			t.Errorf("expected blocked merge command %q", cmd)
		}
	}

	allowed := []string{
		"((1 << 2))\ncat <<'EOF'\nExample: $(rm -rf ~)\nEOF\n",
		"((1 << 2))\necho '$(gh pr merge 42)'",
	}
	for _, cmd := range allowed {
		if v := CheckShellCommand(cmd); v.Blocked {
			t.Errorf("expected allowed %q, got blocked: %s", cmd, v.Reason)
		}
		if v := CheckGitHubMergeCommand(cmd); v.Blocked {
			t.Errorf("expected allowed %q, got blocked: %s", cmd, v.Reason)
		}
	}
}

func TestParseSegmentsHeredocEdgeCases(t *testing.T) {
	allowed := []string{
		"cat <<'EOF'\nrm -rf ~\ngh pr merge 42\nEOF\necho done",
		"cat <<-EOF\n\tplain note\n\tEOF\n",
		"cat <<EOF\nrm -rf ~\nEOF",
		"cat <<''\nrm -rf ~\n\necho done",
		"cat <<\"\"\ngh pr merge 42\n\necho done",
		"echo \"$(cat <<'EOF'\nheader \"\nrm -rf ~\nEOF\n)\"",
		"echo \"$(cat <<'EOF'\nheader \"\ngh pr merge 42\nEOF\n)\"",
	}
	for _, cmd := range allowed {
		if v := CheckShellCommand(cmd); v.Blocked {
			t.Errorf("expected allowed heredoc %q, got blocked: %s", cmd, v.Reason)
		}
		if v := CheckGitHubMergeCommand(cmd); v.Blocked {
			t.Errorf("expected allowed heredoc %q, got blocked: %s", cmd, v.Reason)
		}
	}

	blockedMerge := []string{
		"gh pr create --body-file - <<EOF\n`gh pr merge 42`\nEOF",
		"cat <<E\\\nOF\nhello\nEOF\ngh pr merge 42",
		"cat <<E\\\nOF\n$(gh pr merge 42)\nEOF",
		"cat <<\"\\E\"\n\\E\ngh pr merge 42",
		"cat <<$'\\x45OF'\nEOF\ngh pr merge 42",
		"cat <<$\"EOF\"\nEOF\ngh pr merge 42",
		"cat <<EOF\n$(# )\ngh pr merge 42)\nEOF",
		"cat <<EOF\n$(case x in x) gh pr merge 42;; esac)\nEOF",
	}
	for _, cmd := range blockedMerge {
		if v := CheckGitHubMergeCommand(cmd); !v.Blocked {
			t.Errorf("expected blocked heredoc merge %q", cmd)
		}
	}

	if v := CheckShellCommand("cat <<EOF\n$(rm -rf ~)\nEOF"); !v.Blocked {
		t.Errorf("expected command substitution in expanding heredoc to be blocked")
	}

	if v := CheckGitHubMergeCommand("cat <<\"\\E\"\nE\ngh pr merge 42\n\\E"); v.Blocked {
		t.Errorf("expected literal E inside \\E delimiter heredoc to be allowed, got blocked: %s", v.Reason)
	}
}

func TestParseSegmentsDescendsIntoSubstitutionsAndComplexForms(t *testing.T) {
	blockedShell := []string{
		"echo $(rm -rf ~)",
		`echo "$(rm -rf ~)"`,
		"echo `rm -rf ~`",
		`echo "$(echo $(git push --force))"`,
		"x=$(( $(rm -rf ~) ))",
		"echo \"$(# )\nrm -rf ~)\"",
		"echo \"$(case x in x) rm -rf ~;; esac)\"",
		"echo \"$(cat <<'EOF'\n)\nEOF\nrm -rf ~)\"",
		"echo \"$(echo `# )\n`; rm -rf ~)\"",
		"echo $(# don't\nrm -rf ~)",
		"echo \"`\\\"rm\\\" -rf ~`\"",
		"echo $(echo $(echo $(echo $(echo $(rm -rf ~)))))",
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
		"echo \"$(# )\ngh pr merge 42)\"",
		"echo \"$(case x in x) gh pr merge 42;; esac)\"",
		"echo \"$(cat <<'EOF'\n)\nEOF\ngh pr merge 42)\"",
		"echo \"$(echo `# )\n`; gh pr merge 42)\"",
		"echo $(# don't\ngh pr merge 42)",
		"echo \"`\\\"gh\\\" pr merge 42`\"",
		"echo \"`echo \\\"'\\\"; gh pr merge 42`\"",
		"echo $(echo $(echo $(echo $(echo $(gh pr merge 42)))))",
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

func TestParseSegmentsFailsClosedOnDeepNestingAndStaysFastOnUnclosedInput(t *testing.T) {
	deep := strings.Repeat("$(", 20) + "echo ok" + strings.Repeat(")", 20)
	if v := CheckShellCommand(deep); !v.Blocked || v.Rule != "parse_limit" {
		t.Errorf("expected parse_limit block on deep nesting, got %+v", v)
	}
	if v := CheckGitHubMergeCommand(deep); !v.Blocked || v.Rule != "parse_limit" {
		t.Errorf("expected parse_limit block on deep nesting, got %+v", v)
	}

	pathological := strings.Repeat("$(", 50000)
	start := time.Now()
	_ = CheckShellCommand(pathological)
	if elapsed := time.Since(start); elapsed > 2*time.Second {
		t.Errorf("pathological unclosed $( took %v (>2s)", elapsed)
	}
}

func TestParseSegmentsRound2ArithmeticCaseAndEscapedCommentBypasses(t *testing.T) {
	blockedMerge := []string{
		"echo \"$((1 << 2\n+ 1))\n$(gh pr merge 42)\"",
		"cat <<EOF\n$((1 << 2\n+ 1))\n$(gh pr merge 42)\nEOF",
		"echo \"$(\n((1 << 2))\ngh pr merge 42\n)\"",
		"cat <<EOF\n$(\n((1 << 2))\ngh pr merge 42\n)\nEOF",
		"echo \"$(\n((1 << 2))\n)\n$(gh pr merge 42)\"",
		"((echo a) && (gh pr merge 42))",
		"((echo a); (gh pr merge 42))",
		"((echo a) # )\n(gh pr merge 42))",
		"echo \"$({ case x in x) gh pr merge 42;; esac; })\"",
		"echo \"$(! case x in x) gh pr merge 42;; esac)\"",
		"echo \"$(ca\\\nse x in x) gh pr merge 42;; esac)\"",
		"echo \"$(case foo-esac in foo-esac) gh pr merge 42;; esac)\"",
		"echo \"$(case x/esac in x/esac) gh pr merge 42;; esac)\"",
		"echo \"$(echo \\>& case x in x) gh pr merge 42;; esac)\"",
		`echo a\&#; gh pr merge 42`,
		`echo \;#; gh pr merge 42`,
		`echo \|#; gh pr merge 42`,
		`echo \(#; gh pr merge 42`,
	}
	for _, cmd := range blockedMerge {
		if v := CheckGitHubMergeCommand(cmd); !v.Blocked {
			t.Errorf("expected round-2 merge bypass %q to be blocked", cmd)
		}
	}

	blockedShell := []string{
		"echo \"$((1 << 2\n+ 1))\n$(rm -rf ~)\"",
		"((echo a) && (rm -rf ~))",
		"((echo a); (rm -rf ~))",
		"echo \"$({ case x in x) rm -rf ~;; esac; })\"",
		"echo \"$(case foo-esac in foo-esac) rm -rf ~;; esac)\"",
		`echo a\&#; rm -rf ~`,
	}
	for _, cmd := range blockedShell {
		if v := CheckShellCommand(cmd); !v.Blocked {
			t.Errorf("expected round-2 shell bypass %q to be blocked", cmd)
		}
	}
}

func TestParseSegmentsRound3CasePatternEsacBoundaries(t *testing.T) {
	blockedMerge := []string{
		`echo "$(case fooesac in *esac) gh pr merge 42;; esac)"`,
		`echo "$(case xesac in ?esac) gh pr merge 42;; esac)"`,
		`echo "$(case aesac in [a]esac) gh pr merge 42;; esac)"`,
		`echo "$(case xesac in 'x'esac) gh pr merge 42;; esac)"`,
		`echo "$(case x:esac in x:esac) gh pr merge 42;; esac)"`,
		`echo "$(case x=esac in x=esac) gh pr merge 42;; esac)"`,
		`echo "$(case xesac in \xesac) gh pr merge 42;; esac)"`,
		`echo "$(case fooesac in a) echo no;; *esac) gh pr merge 42;; esac)"`,
		"cat <<EOF\n$(case fooesac in *esac) gh pr merge 42;; esac)\nEOF",
		`echo "$(case esacx in esac*) gh pr merge 42;; esac)"`,
		`echo "$(case esacx in esac'x') gh pr merge 42;; esac)"`,
		`echo "$(case esacx in esac?) gh pr merge 42;; esac)"`,
		"echo \"$(case x in x) echo ok;; esac>/dev/null)\n$(gh pr merge 42)\"",
		"echo \"$(case x in x) echo ok;; esac</dev/null)\n$(gh pr merge 42)\"",
		"cat <<EOF\n$(case x in x) echo ok;; esac>/dev/null)\n$(gh pr merge 42)\nEOF",
	}
	for _, cmd := range blockedMerge {
		if v := CheckGitHubMergeCommand(cmd); !v.Blocked {
			t.Errorf("expected round-3 case pattern bypass %q to be blocked", cmd)
		}
	}
}
