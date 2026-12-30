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
		{"subshell_sh_echo_heredoc", "(sh; echo ok) <<EOF\ngh pr merge 42\nEOF"},
		{"brace_sh_echo_heredoc", "{ sh; echo ok; } <<EOF\ngh pr merge 42\nEOF"},
		{"subshell_sh_and_true_heredoc", "(sh && true) <<EOF\ngh pr merge 42\nEOF"},
		{"subshell_sh_herestring", "(sh) <<< \"gh pr merge 42\""},
		{"func_sh_heredoc", "f() { sh; }; f <<EOF\ngh pr merge 42\nEOF"},
		{"func_direct_merge", "f() { gh pr merge 42; }; f"},
		{"func_direct_rm", "f() { rm -rf ~; }; f"},
		{"func_subshell_swallow", "f() ( echo ok ); gh pr merge 42"},
		{"func_nested_brace_heredoc", "f() { { echo ok; }; sh; }; f <<EOF\ngh pr merge 42\nEOF"},
		{"func_indirect_heredoc", "g() { sh; }; f() { g; }; f <<EOF\ngh pr merge 42\nEOF"},
		{"func_var_heredoc", "x=sh; f() { $x; }; f <<EOF\ngh pr merge 42\nEOF"},
		{"func_keyword_no_parens", "function f { sh; }; f <<EOF\ngh pr merge 42\nEOF"},
		{"func_double_space", "function  f() { sh; }; f <<EOF\ngh pr merge 42\nEOF"},
		{"func_hyphen_name", "f-g() { sh; }; f-g <<EOF\ngh pr merge 42\nEOF"},
		{"func_nested_subshell", "f() ( (echo ok); sh ); f <<EOF\ngh pr merge 42\nEOF"},
		{"func_after_then", "if true; then f() { sh; }; fi; f <<EOF\ngh pr merge 42\nEOF"},
		{"func_colon_name", "f:g() { sh; }; f:g <<EOF\ngh pr merge 42\nEOF"},
		{"func_dot_name", "f.g() { sh; }; f.g <<EOF\ngh pr merge 42\nEOF"},
		{"func_global_var_mutation", "x=echo; f() { x=gh; }; f; $x pr merge 42"},
		{"func_exec_fd_mutation", "f() { exec 3<<EOF\ngh pr merge 42\nEOF\n}; f; sh <&3"},
		{"cat_herestring_pipe_sh", "cat <<< \"gh pr merge 42\" | sh"},
		{"cat_fd_pipe_sh", "exec 3<<EOF\ngh pr merge 42\nEOF\ncat <&3 | sh"},
		{"cat_heredoc_pipe_while", "cat <<EOF | while read -r l; do sh -c \"$l\"; done\ngh pr merge 42\nEOF"},
		{"nested_subshell_then_echo_heredoc", "((sh); echo ok) <<EOF\ngh pr merge 42\nEOF"},
		{"nested_brace_subshell_echo_heredoc", "{ (sh); echo ok; } <<EOF\ngh pr merge 42\nEOF"},
		{"exec_dup_fd4_from_fd3", "exec 3<<EOF\ngh pr merge 42\nEOF\nexec 4<&3; sh <&4"},
		{"exec_dup_stdin_from_fd3", "exec 3<<EOF\ngh pr merge 42\nEOF\nexec 0<&3; sh"},
		{"exec_named_fd_overrides_var", "fd=other; exec {fd}<<EOF\ngh pr merge 42\nEOF\nsh <&${fd}"},
		{"timeout_shell_var_heredoc", "timeout 5 \"$SHELL\" <<EOF\ngh pr merge 42\nEOF"},
		{"nice_shell_var_heredoc", "nice \"$SHELL\" <<EOF\ngh pr merge 42\nEOF"},
		{"env_u_shell_var_heredoc", "env -u FOO \"$SHELL\" <<EOF\ngh pr merge 42\nEOF"},
		{"xargs_I_shell_var_heredoc", "xargs -I {} \"$SHELL\" -c {} <<EOF\ngh pr merge 42\nEOF"},
		{"var_slice_transform", "x=ghXYZ; ${x:0:2} pr merge 42"},
		{"var_prefix_strip", "x=Xgh; ${x#X} pr merge 42"},
		{"var_replace_transform", "x=xh; ${x/x/g} pr merge 42"},
		{"sh_c_proc_self_fd_0", "sh -c 'source /proc/self/fd/0' <<EOF\ngh pr merge 42\nEOF"},
		{"eval_nonleading_head", "eval 'x=1; $(head)' <<EOF\ngh pr merge 42\nEOF"},
		{"eval_and_head", "eval 'true && $(head)' <<EOF\ngh pr merge 42\nEOF"},
		{"exec_fd_heredoc", "exec 3<<EOF\ngh pr merge 42\nEOF\nsh <&3"},
		{"exec_named_fd_heredoc", "exec {fd}<<EOF\ngh pr merge 42\nEOF\nsh <&${fd}"},
		{"exec_move_fd_heredoc", "exec 3<<EOF\ngh pr merge 42\nEOF\nsh <&3-"},
		{"exec_var_fd_heredoc", "exec 3<<EOF\ngh pr merge 42\nEOF\nfd=3; sh <&$fd"},
		{"exec_fd_herestring", "exec 3<<<\"gh pr merge 42\"; sh <&3"},
		{"sh_curly_fd_heredoc", "sh {fd}>&1 <<EOF\ngh pr merge 42\nEOF"},
		{"while_read_sh_c_heredoc", "while read -r l; do sh -c \"$l\"; done <<EOF\ngh pr merge 42\nEOF"},
		{"while_nested_for_before", "while read -r l; do for i in 1; do echo \"$i\"; done; sh -c \"$l\"; done <<EOF\ngh pr merge 42\nEOF"},
		{"while_nested_for_after", "while read -r l; do sh -c \"$l\"; for i in 1; do echo \"$i\"; done; done <<EOF\ngh pr merge 42\nEOF"},
		{"until_read_sh_c_heredoc", "until ! read -r l; do sh -c \"$l\"; done <<EOF\ngh pr merge 42\nEOF"},
		{"while_func_call_heredoc", "f() { sh -c \"$1\"; }; while read -r l; do f \"$l\"; done <<EOF\ngh pr merge 42\nEOF"},
		{"while_herestring", "while read -r l; do sh -c \"$l\"; done <<< \"gh pr merge 42\""},
		{"while_fd_ref", "exec 3<<EOF\ngh pr merge 42\nEOF\nwhile read -r l; do sh -c \"$l\"; done <&3"},
		{"xargs_sh_heredoc", "(xargs -0 sh -c) <<EOF\ngh pr merge 42\nEOF"},
		{"cat_pipe_sh_heredoc", "cat <<EOF | sh\ngh pr merge 42\nEOF"},
		{"sh_c_dot_stdin", "sh -c '. /dev/stdin' <<EOF\ngh pr merge 42\nEOF"},
		{"sh_c_nested_bash", "sh -c 'bash' <<EOF\ngh pr merge 42\nEOF"},
		{"subshell_shell_var_heredoc", "(\"$SHELL\") <<EOF\ngh pr merge 42\nEOF"},
		{"subshell_default_var_heredoc", "(${x:-sh}) <<EOF\ngh pr merge 42\nEOF"},
		{"subshell_default_shell_var", "(${x:-$SHELL}) <<EOF\ngh pr merge 42\nEOF"},
		{"exec_shell_var_heredoc", "exec \"$SHELL\" <<EOF\ngh pr merge 42\nEOF"},
		{"env_prefix_shell_var_heredoc", "FOO=1 \"$SHELL\" <<EOF\ngh pr merge 42\nEOF"},
		{"eval_cat_heredoc", "(eval \"$(cat)\") <<EOF\ngh pr merge 42\nEOF"},
		{"read_eval_heredoc", "(read l; eval $l) <<EOF\ngh pr merge 42\nEOF"},
		{"var_assigned_cmd", "x=gh; $x pr merge 42"},
		{"var_partial_braced", "x=g; ${x}h pr merge 42"},
		{"var_partial_concat", "x=g; $x\"h\" pr merge 42"},
		{"var_assign_default", "${x:=gh} pr merge 42"},
		{"export_var_cmd", "export x=gh; $x pr merge 42"},
		{"multiword_var_cmd", "x=\"gh pr merge 42\"; $x"},
		{"subshell_no_leak_var", "x=gh; (x=echo); $x pr merge 42"},
		{"subshell_no_leak_func", "f() { sh; }; (f() { echo ok; }); f <<EOF\ngh pr merge 42\nEOF"},
		{"subshell_no_leak_fd", "exec 3<<EOF\ngh pr merge 42\nEOF\n(exec 3<<'X'\necho ok\nX\n); sh <&3"},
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
		{"func_nested_bash_honest", "f() { bash -c 'bash -c \"echo ok\"'; }; f <<EOF\nplain text\nEOF"},
		{"read_note_heredoc", "read -r note <<'EOF'\ngh pr merge 42\nEOF\necho \"$note\""},
		{"transient_fd_does_not_override_exec", "exec 3<<<'echo SAFE'; echo hi 3<<'EOF'\ngh pr merge 42\nEOF\nsh <&3"},
		{"empty_set_var_dash_default", "x=''; ${x-sh} <<'EOF'\ngh pr merge 42\nEOF"},
		{"single_quoted_shell_var", "'$SHELL' <<'EOF'\ngh pr merge 42\nEOF"},
		{"escaped_shell_var", "\\$SHELL <<'EOF'\ngh pr merge 42\nEOF"},
		{"double_quoted_escaped_shell_var", "\"\\$SHELL\" <<'EOF'\ngh pr merge 42\nEOF"},
		{"bash_c_echo_pwd_heredoc", "bash -c 'echo $PWD' <<'EOF'\nDo not run gh pr merge 42\nEOF"},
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

func TestExpandInlineVarsNilAliasRegression(t *testing.T) {
	if got := expandInlineVars("${x:=gh}$x", newParseEnv(), true); got != "ghgh" {
		t.Fatalf("expected ghgh after lazy map allocation in same token, got %q", got)
	}
}
