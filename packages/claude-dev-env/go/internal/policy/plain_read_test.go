package policy

import "testing"

func TestIsPlainRead(t *testing.T) {
	for command, want := range map[string]bool{
		"ls -la":                            true,
		"cat a | grep b | wc -l":            true,
		"git status --short && git diff":    true,
		"grep -rn x . 2>/dev/null; ls 2>&1": true,
		"":                                  false,
		"echo hi > file":                    false,
		"echo hi >/dev/null.txt":            false,
		"echo hi 2>&1file":                  false,
		"cat <<E | sh\nrm x\nE":             false,
		"ls; rm -rf x":                      false,
		"ls $(touch x)":                     false,
		"ls | xargs rm":                     false,
		"bash -c 'rm x'":                    false,
		"git push":                          false,
		"git -C x commit -m y":              false,
		"gh pr view 1":                      false,
		"ls | tee out":                      false,
		"cat f\ncp a b":                     false,
	} {
		if got := IsPlainRead(command); got != want {
			t.Errorf("IsPlainRead(%q) = %v, want %v", command, got, want)
		}
	}
}
