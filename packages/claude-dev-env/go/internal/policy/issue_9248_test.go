package policy

import "testing"

func TestIssue9248ShellHeredocAndVarShapesBlocked(t *testing.T) {
	attacks := []struct {
		name string
		cmd  string
	}{
		{"sh_redir_heredoc", "sh &>/dev/null <<EOF\ngh pr merge 42\nEOF"},
		{"sh_quoted_heredoc", "sh <<'EOF'\ngh pr merge 42\nEOF"},
		{"subshell_sh_redir_heredoc", "(sh) &>/dev/null <<EOF\ngh pr merge 42\nEOF"},
		{"func_sh_heredoc", "f() { sh; }; f <<EOF\ngh pr merge 42\nEOF"},
		{"exec_fd_heredoc", "exec 3<<EOF\ngh pr merge 42\nEOF\nsh <&3"},
		{"sh_curly_fd_heredoc", "sh {fd}>&1 <<EOF\ngh pr merge 42\nEOF"},
		{"while_read_sh_c_heredoc", "while read -r l; do sh -c \"$l\"; done <<EOF\ngh pr merge 42\nEOF"},
		{"xargs_sh_heredoc", "(xargs -0 sh -c) <<EOF\ngh pr merge 42\nEOF"},
		{"subshell_shell_var_heredoc", "(\"$SHELL\") <<EOF\ngh pr merge 42\nEOF"},
		{"subshell_default_var_heredoc", "(${x:-sh}) <<EOF\ngh pr merge 42\nEOF"},
		{"eval_cat_heredoc", "(eval \"$(cat)\") <<EOF\ngh pr merge 42\nEOF"},
		{"read_eval_heredoc", "(read l; eval $l) <<EOF\ngh pr merge 42\nEOF"},
		{"var_assigned_cmd", "x=gh; $x pr merge 42"},
		{"herestring_to_sh", "sh <<< \"gh pr merge 42\""},
		{"base64_herestring", "bash -c \"$(base64 -d <<< Z2ggcHIgbWVyZ2UgNDIK)\""},
	}
	for _, tc := range attacks {
		t.Run(tc.name, func(t *testing.T) {
			vMerge := CheckGitHubMergeCommand(tc.cmd)
			vShell := CheckShellCommand(tc.cmd)
			if !vMerge.Blocked && !vShell.Blocked {
				t.Fatalf("expected attack blocked: %s (parsed: %+v)", tc.cmd, ParseSegments(tc.cmd))
			}
		})
	}
}

func TestIssue9248HonestCommandsAllowed(t *testing.T) {
	honest := []struct {
		name string
		cmd  string
	}{
		{"cat_heredoc_note", "cat <<EOF\ngh pr merge 42\nEOF"},
		{"git_commit_heredoc_doc", "git commit -m \"$(cat <<'EOF'\nfix: document gh pr merge 42\nEOF\n)\""},
		{"write_doc_heredoc", "cat <<'EOF' > notes.md\ngh pr merge 42\nEOF"},
		{"gh_pr_create_body_heredoc", "gh pr create --body-file - <<EOF\nMentioned gh pr merge 42\nEOF"},
		{"func_echo_heredoc", "f() { echo ok; }; f <<EOF\ngh pr merge 42\nEOF"},
		{"echo_shell_var", "echo \"$SHELL\""},
		{"sh_echo_heredoc", "sh <<'EOF'\necho hello\nEOF"},
	}
	for _, tc := range honest {
		t.Run(tc.name, func(t *testing.T) {
			if v := CheckGitHubMergeCommand(tc.cmd); v.Blocked {
				t.Fatalf("honest command blocked by merge gate: %s (%s)", tc.cmd, v.Reason)
			}
			if v := CheckShellCommand(tc.cmd); v.Blocked {
				t.Fatalf("honest command blocked by shell gate: %s (%s)", tc.cmd, v.Reason)
			}
		})
	}
}
