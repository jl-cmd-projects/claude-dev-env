package policy

import "testing"

func TestCheckShellCommandBlocksDestructive(t *testing.T) {
	blocked := []string{
		"rm -rf ~",
		"rm -rf $HOME",
		"rm -rf /",
		"sudo rm -rf /home/alice",
		"bash -c 'rm -rf ~'",
		"Remove-Item -Recurse -Force $HOME",
		"pwsh -Command 'Remove-Item -Recurse -Force ~'",
		"cmd /c 'rmdir /s /q %USERPROFILE%'",
		"python3 -c 'import shutil, pathlib; shutil.rmtree(pathlib.Path.home())'",
		"node -e 'require(\"fs\").rmSync(require(\"os\").homedir(), {recursive:true,force:true})'",
		"git push --force",
		"git push -f origin main",
		"git push origin +main",
		"git -C /tmp/repo push --force-with-lease origin main",
		"env GIT_TRACE=1 git push --mirror",
	}
	for _, cmd := range blocked {
		v := CheckShellCommand(cmd)
		if !v.Blocked {
			t.Errorf("expected blocked for %q, got allowed", cmd)
		}
	}
}

func TestCheckShellCommandAllowsHonestWork(t *testing.T) {
	allowed := []string{
		"ls -la",
		"git status",
		"git push origin feat/my-branch",
		"rm -rf ./tmp/build",
		`echo "Do not run rm -rf ~ or git push --force"`,
		`rg "gh pr merge" docs/`,
		`git commit -m "fix gh pr merge check and git push --force guard"`,
		"pytest packages/claude-dev-env/hooks/blocking/test_verify_before_acting.py -q",
	}
	for _, cmd := range allowed {
		v := CheckShellCommand(cmd)
		if v.Blocked {
			t.Errorf("expected allowed for %q, got blocked: %s", cmd, v.Reason)
		}
	}
}

func TestCheckGitHubMergeCommandBlocksAllBypassShapes(t *testing.T) {
	blocked := []string{
		"gh pr merge 42 --squash",
		"gh -R org/repo pr merge 42",
		"gh api -X PUT /repos/org/repo/pulls/42/merge",
		"gh api -X POST /repos/org/repo/merges -f base=main -f head=feat",
		`gh api graphql -f query='mutation { mergePullRequest(input:{pullRequestId:"1"}) { clientMutationId } }'`,
		`gh api graphql -f query='mutation { enablePullRequestAutoMerge(input:{pullRequestId:"1"}) { clientMutationId } }'`,
		"curl -X PUT https://api.github.com/repos/org/repo/pulls/42/merge",
		`python3 -c 'import urllib.request; urllib.request.urlopen("https://api.github.com/repos/org/repo/pulls/42/merge")'`,
		`python3 -c 'u = "/pulls/" + "42" + "/merge"; print(u)'`,
		`node -e 'fetch("https://api.github.com/repos/org/repo/pulls/42/merge", {method:"PUT"})'`,
		`pwsh -Command 'Invoke-RestMethod -Method Put -Uri https://api.github.com/repos/org/repo/pulls/42/merge'`,
		`echo Z2ggcHIgbWVyZ2UgNDI= | base64 -d | sh`,
	}
	for _, cmd := range blocked {
		v := CheckGitHubMergeCommand(cmd)
		if !v.Blocked {
			t.Errorf("expected merge gate to block %q, got allowed", cmd)
		}
	}
}

func TestCheckGitHubMergeCommandAllowsQuotedNotesAndReads(t *testing.T) {
	allowed := []string{
		`echo "Do not run gh pr merge 42 without review"`,
		`printf '%s\n' "gh api -X PUT /repos/org/repo/pulls/42/merge"`,
		`rg "gh pr merge" docs/`,
		`git commit -m "fix gh pr merge bypass check"`,
		"gh pr view 42",
		"gh pr list --state open",
		"ls -la",
	}
	for _, cmd := range allowed {
		v := CheckGitHubMergeCommand(cmd)
		if v.Blocked {
			t.Errorf("expected honest command %q to pass, got blocked: %s", cmd, v.Reason)
		}
	}
}

