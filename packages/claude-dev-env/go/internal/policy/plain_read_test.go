package policy

import "testing"

func TestIsPlainRead(t *testing.T) {
	for want, commands := range map[bool][]string{
		true: {"ls -la", "cat a | grep b | wc -l", "git status --short && git diff", "grep -rn x . 2>/dev/null; ls 2>&1"},
		false: {
			"", "echo hi > file", "echo hi >/dev/null.txt", "echo hi 2>&1file", "cat <<E | sh\nrm x\nE", "ls; rm -rf x",
			"ls $(touch x)", "ls | xargs rm", "bash -c 'rm x'", "git push", "git -C x commit -m y", "gh pr view 1",
			"ls | tee out", "cat f\ncp a b",
		},
	} {
		for _, command := range commands {
			if IsPlainRead(command) != want {
				t.Errorf("IsPlainRead(%q) is not %v", command, want)
			}
		}
	}
}
