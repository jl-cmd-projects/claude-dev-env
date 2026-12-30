package policy

import "testing"

func TestCheckGitHubMergeBlocksEnqueuePullRequest(t *testing.T) {
	blocked := []string{
		`gh api graphql -f query='mutation { enqueuePullRequest(input:{pullRequestId:"1"}) { clientMutationId } }'`,
		`gh api --jq . graphql -f query='mutation { enqueuePullRequest(input:{pullRequestId:"1"}) { clientMutationId } }'`,
		`python3 -c 'm = "enqueue" + "PullRequest"; print(m)'`,
		`curl -X POST https://api.github.com/graphql -d '{"query":"mutation { enqueuePullRequest(input:{pullRequestId:\"1\"}) { clientMutationId } }"}'`,
		`pwsh -Command 'Invoke-RestMethod -Method Post -Uri https://api.github.com/graphql -Body "enqueuePullRequest"'`,
		`gh api --jq . /repos/org/repo/pulls/42/merge`,
		`gh api -q . /repos/org/repo/pulls/42/merge`,
		`gh api -t '{{.}}' /repos/org/repo/pulls/42/merge`,
	}
	for _, cmd := range blocked {
		if v := CheckGitHubMergeCommand(cmd); !v.Blocked {
			t.Errorf("expected enqueue/merge bypass %q to be blocked", cmd)
		}
	}

	allowed := []string{
		`echo "enqueuePullRequest"`,
		`gh pr view 42`,
		`gh api --jq . /repos/org/repo/pulls/42`,
	}
	for _, cmd := range allowed {
		if v := CheckGitHubMergeCommand(cmd); v.Blocked {
			t.Errorf("expected honest command %q to be allowed, got blocked: %s", cmd, v.Reason)
		}
	}
}

func TestParseSegmentsUnwrapsAdditionalWrappers(t *testing.T) {
	blockedMerge := []string{
		`find . -exec gh pr merge 42 \;`,
		`find . -execdir gh pr merge 42 +`,
		`find . -ok gh pr merge 42 \;`,
		`find . -okdir gh pr merge 42 \;`,
		`find . -exec bash -c 'gh pr merge 42' \;`,
		`echo 42 | xargs gh pr merge`,
		`echo 42 | xargs -I {} gh pr merge {}`,
		`echo 42 | xargs -n 1 gh pr merge`,
		`coproc gh pr merge 42`,
		`nice -n 10 gh pr merge 42`,
		`env -u FOO gh pr merge 42`,
		`timeout -k 5 10 gh pr merge 42`,
		`Start-Process gh -ArgumentList 'pr','merge','42'`,
		`saps -FilePath gh -ArgumentList pr,merge,42`,
		`eval "gh pr merge 42"`,
	}
	for _, cmd := range blockedMerge {
		if v := CheckGitHubMergeCommand(cmd); !v.Blocked {
			t.Errorf("expected wrapped merge %q to be blocked", cmd)
		}
	}

	blockedShell := []string{
		`find . -exec rm -rf ~ \;`,
		`find . -exec bash -c 'rm -rf ~' \;`,
		`echo ~ | xargs rm -rf`,
		`coproc rm -rf ~`,
		`nice -n 10 rm -rf ~`,
		`env -u FOO rm -rf ~`,
		`timeout -k 5 10 rm -rf ~`,
		`Start-Process rm -ArgumentList '-rf','~'`,
		`eval "rm -rf ~"`,
	}
	for _, cmd := range blockedShell {
		if v := CheckShellCommand(cmd); !v.Blocked {
			t.Errorf("expected wrapped shell command %q to be blocked", cmd)
		}
	}

	allowed := []string{
		`find . -name '*.py'`,
		`find . -name '*.py' -exec grep "gh pr merge" {} +`,
		`find . -exec rm -rf ./build \;`,
		`echo foo | xargs echo`,
		`nice -n 10 pytest -q`,
	}
	for _, cmd := range allowed {
		if v := CheckShellCommand(cmd); v.Blocked {
			t.Errorf("expected honest wrapped command %q to be allowed, got blocked: %s", cmd, v.Reason)
		}
		if v := CheckGitHubMergeCommand(cmd); v.Blocked {
			t.Errorf("expected honest wrapped command %q to be allowed, got blocked: %s", cmd, v.Reason)
		}
	}
}

func TestCheckGitHubMergeDecodesMultipleBase64Payloads(t *testing.T) {
	cmd := `echo aGVsbG93b3JsZDEyMzQ1Ng== && echo Z2ggcHIgbWVyZ2UgNDI= | base64 -d | sh`
	if v := CheckGitHubMergeCommand(cmd); !v.Blocked {
		t.Errorf("expected second base64 merge payload to be blocked")
	}

	honest := `echo aGVsbG93b3JsZDEyMzQ1Ng== | base64 -d`
	if v := CheckGitHubMergeCommand(honest); v.Blocked {
		t.Errorf("expected benign base64 payload to be allowed, got blocked: %s", v.Reason)
	}
}
