#Requires -Version 7.0
<#
.SYNOPSIS
  Fast-forward a local main-tracking mirror to its remote main.

.DESCRIPTION
  Runs against any working tree that is meant to stay on one branch and follow
  a remote, such as a read-only mirror kept current by a scheduled task.

  Safety rules:
  - Only runs when the checked-out branch is the named branch, unless
    -Mirror is passed
  - Only runs when there are no tracked changes (untracked files are fine),
    unless -StashDirty is passed. A -Mirror return stashes the tree the old
    checkout left whatever -StashDirty says
  - Uses merge --ff-only (never force, never hard reset, never clean)
  - When another process already copied files into a -Mirror tree from a
    newer remote commit, moves HEAD to the newest such commit with a mixed reset, which
    writes no files and creates no stash. Files that match no commit, or
    still wait for their copy, stay on disk
  - When a -Mirror tree diverged from the remote, keeps the old tip under
    refs/mirror-backup/, moves HEAD with a mixed reset, and stashes every
    tracked file that still differs from the remote
  - After a run that synced or adopted copied files, drops each
    pre-sync stash entry whose files all match HEAD, and exits 5 when more
    than 5 pre-sync entries still differ from HEAD
  - Logs and exits non-zero on skip, diverge, or failure so a Task Scheduler
    history row can surface a problem instead of a silent no-op

  Exit codes: 0 success, 1 git operation failed, 2 configuration or repo
  problem, 3 skipped by a safety rule, 4 diverged from the remote (a -Mirror
  tree realigns instead), 5 synced but more than 5 pre-sync stash entries
  still hold edits that differ from HEAD.

.PARAMETER RepoPath
  Absolute path to the git working tree. Required.

.PARAMETER Remote
  Remote name whose main is the source of truth (default: origin).

.PARAMETER Branch
  Local branch that must be checked out (default: main).

.PARAMETER StashDirty
  Changes the tracked-changes branch from skip to stash. With the switch, a
  tree carrying tracked modifications is stashed with the message
  "pre-sync stash <yyyy-MM-dd>: uncommitted other-stream edits before ff to
  <remote>/<branch>" right before the fast-forward. The entry stays in the
  stash list while any file it holds differs from HEAD, and a run that ends
  on the remote tip drops it once every such file matches HEAD. Untracked
  files are never stashed.
  The stash runs only when the fast-forward is going to happen, so an
  already-up-to-date or diverged run creates no stash entry. A -Mirror run
  that finds files copied in from a newer remote commit adopts that commit instead
  and creates no stash entry. If the
  fast-forward then fails, the stash is popped back so the edits do not go
  missing; when that pop also fails, the log names the stash entry so the
  operator can recover it by hand.

.PARAMETER Mirror
  Marks the tree as a mirror that must always sit on the named branch. With
  the switch, a checkout found on another branch or a detached HEAD is moved
  back: HEAD points at the local named branch again and a mixed reset moves
  the index there. Every path that still holds the old checkout's content,
  including files only the old checkout tracked, is stashed as "mirror
  return <yyyy-MM-dd>: tree of <checkout> at <tip>", which puts the named
  branch's files back. This stash runs with or without -StashDirty, because
  a mirror's tree belongs to the named branch. The log names the checkout
  and tip it left. A checkout with staged changes is skipped, so no staged
  content is lost. When a step of the return fails, HEAD and the index go
  back to the old checkout and the run exits 1. Without the switch, any
  other checkout is skipped.

  A mirror whose history diverged from the remote, as after a rewrite of the
  remote history, realigns instead of exiting 4. The old tip stays reachable
  as refs/mirror-backup/<yyyy-MM-dd>-<tip>, HEAD and the index move to the
  remote tip with a mixed reset, and every tracked file that still differs is
  stashed as "mirror realign <yyyy-MM-dd>: tree before moving <tip> to
  <remote>/<branch>". Untracked files are never touched. A staged index skips
  the realign. When a step fails, HEAD goes back to the old tip and the run
  exits 1.

  A return or a realign records the tip it leaves under
  refs/mirror-move/unfinished until it ends. When a run is cut short in
  between, the next -Mirror run on the named branch finds that ref, stashes
  every tracked file that differs from HEAD as "mirror resume <yyyy-MM-dd>:
  tree of a move from <tip> that was cut short", which puts the missing and
  stale files back, and then syncs as usual. This stash runs with or without
  -StashDirty.

.PARAMETER LogPath
  Absolute path to the run log (default: $HOME\.claude\logs\sync-repo-main.log).
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [string]$RepoPath,
    [string]$Remote = 'origin',
    [string]$Branch = 'main',
    [switch]$StashDirty,
    [switch]$Mirror,
    [string]$LogPath = (Join-Path $HOME '.claude\logs\sync-repo-main.log')
)

$ErrorActionPreference = 'Stop'
$script:maxKeptSyncStashes = 5
$script:unfinishedMoveRef = 'refs/mirror-move/unfinished'

$logDirectory = Split-Path -Parent $LogPath
if (-not (Test-Path -LiteralPath $logDirectory)) {
    New-Item -ItemType Directory -Force -Path $logDirectory | Out-Null
}

function Write-SyncLog {
    param(
        [Parameter(Mandatory)]
        [string]$Level,
        [Parameter(Mandatory)]
        [string]$Message
    )
    $line = '{0} [{1}] {2}' -f (Get-Date -Format 'o'), $Level, $Message
    Add-Content -LiteralPath $LogPath -Value $line -Encoding utf8
    try {
        Write-Host $line
    }
    catch {
        Add-Content -LiteralPath $LogPath -Value ('{0} [WARN] console write failed: {1}' -f (Get-Date -Format 'o'), $_.Exception.Message) -Encoding utf8
    }
}

function Get-GitExecutable {
    $command = Get-Command git -ErrorAction SilentlyContinue
    if ($null -eq $command) {
        throw 'git executable not found on PATH'
    }
    return $command.Source
}

function Invoke-Git {
    param(
        [Parameter(Mandatory)]
        [string[]]$Arguments,
        [switch]$KeepWhitespace
    )
    $output = & $script:gitPath -C $RepoPath @Arguments 2>&1
    $exitCode = $LASTEXITCODE
    if ($exitCode -eq 0) {
        $output = @($output | Where-Object { $_ -isnot [System.Management.Automation.ErrorRecord] })
    }
    return [pscustomobject]@{
        ExitCode = $exitCode
        Output   = if ($KeepWhitespace) { $output -join "`n" } else { ($output | Out-String).Trim() }
    }
}

function Get-GitDecoration {
    <#
      Reads a value used only to decorate a log line. The sync has already
      succeeded by the time these run, so a failure here returns a placeholder
      rather than turning a completed sync into a failed run.
    #>
    param(
        [Parameter(Mandatory)]
        [string[]]$Arguments,
        [Parameter(Mandatory)]
        [string]$Placeholder
    )
    $result = Invoke-Git -Arguments $Arguments
    if ($result.ExitCode -ne 0 -or -not $result.Output.Trim()) {
        return $Placeholder
    }
    return $result.Output
}

function Invoke-GitOrExit {
    param(
        [Parameter(Mandatory)]
        [string[]]$Arguments,
        [Parameter(Mandatory)]
        [string]$FailureMessage,
        [Parameter(Mandatory)]
        [int]$FailureExitCode
    )
    $result = Invoke-Git -Arguments $Arguments
    if ($result.ExitCode -ne 0) {
        Write-SyncLog -Level 'ERROR' -Message "${FailureMessage}: $($result.Output)"
        exit $FailureExitCode
    }
    return $result.Output
}

function Complete-MirrorMove {
    $null = Invoke-GitOrExit -Arguments @('update-ref', '-d', $script:unfinishedMoveRef) `
        -FailureMessage "cannot remove $($script:unfinishedMoveRef)" -FailureExitCode 1
}

function Resume-MirrorMove {
    <#
      Finishes a return or a realign that an earlier run started and never
      ended. HEAD may already sit on its new tip while tracked files are
      missing or still hold the old checkout's content. A stash keeps what the
      tree holds and puts every tracked file back to HEAD. When the stash
      fails, the ref stays, so the next run tries again.
    #>
    $unfinishedResult = Invoke-Git -Arguments @('rev-parse', '--verify', '-q', $script:unfinishedMoveRef)
    if ($unfinishedResult.ExitCode -ne 0) {
        return
    }
    $leftTip = $unfinishedResult.Output
    $resumeStashMessage = 'mirror resume {0}: tree of a move from {1} that was cut short' -f (Get-Date -Format 'yyyy-MM-dd'), $leftTip
    $null = Invoke-GitOrExit -Arguments @('stash', 'push', '-m', $resumeStashMessage) `
        -FailureMessage "an earlier move from $leftTip was cut short and restoring the tree failed" -FailureExitCode 1
    Complete-MirrorMove
    Write-SyncLog -Level 'MIRROR' -Message "an earlier move from $leftTip was cut short; every tracked file is back at HEAD and any that differed are stashed as '$resumeStashMessage'"
}

function Invoke-MirrorReturn {
    <#
      Moves a mirror found on another branch or a detached HEAD back to the
      named branch. HEAD and the index move first, then every path where the
      tree still holds the old checkout's content is stashed, including files
      only the old checkout tracked. Any failure puts HEAD and the index back
      on the old checkout, so the next run meets the same state and tries again.
    #>
    param(
        [Parameter(Mandatory)]
        [AllowEmptyString()]
        [string]$LeftBranch
    )
    $leftCheckoutName = if ($LeftBranch) { "branch '$LeftBranch'" } else { 'detached HEAD' }
    $stagedResult = Invoke-Git -Arguments @('diff', '--cached', '--quiet')
    if ($stagedResult.ExitCode -ne 0) {
        Write-SyncLog -Level 'SKIP' -Message "mirror return refused: $leftCheckoutName has staged changes"
        exit 3
    }
    $leftTip = Invoke-GitOrExit -Arguments @('rev-parse', 'HEAD') `
        -FailureMessage 'cannot read the tip of the checkout being left' -FailureExitCode 2
    $null = Invoke-GitOrExit -Arguments @('rev-parse', '--verify', '-q', "refs/heads/$Branch") `
        -FailureMessage "mirror has no local $Branch branch to return to" -FailureExitCode 2
    $leftOnlyResult = Invoke-Git -Arguments @('diff', '--name-only', '--no-renames', '-z', '--diff-filter=A', "refs/heads/$Branch", $leftTip)
    if ($leftOnlyResult.ExitCode -ne 0) {
        Write-SyncLog -Level 'ERROR' -Message "mirror return skipped: cannot list files only $leftCheckoutName tracks: $($leftOnlyResult.Output)"
        exit 1
    }
    $null = Invoke-GitOrExit -Arguments @('update-ref', $script:unfinishedMoveRef, $leftTip) `
        -FailureMessage 'cannot record the mirror return' -FailureExitCode 1
    $null = Invoke-GitOrExit -Arguments @('symbolic-ref', 'HEAD', "refs/heads/$Branch") `
        -FailureMessage "cannot point HEAD at $Branch" -FailureExitCode 1

    $resetResult = Invoke-Git -Arguments @('reset', '-q')
    $changedResult = if ($resetResult.ExitCode -eq 0) { Invoke-Git -Arguments @('diff', '--name-only', '--no-renames', '-z') } else { $resetResult }
    $failure = if ($resetResult.ExitCode -ne 0) { "mixed reset onto $Branch failed: $($resetResult.Output)" }
               elseif ($changedResult.ExitCode -ne 0) { "cannot list the tree left by $leftCheckoutName`: $($changedResult.Output)" }
    $leftTreeNote = 'the tree already matched'
    if (-not $failure) {
        $allLeftPaths = [System.Collections.Generic.List[string]]::new()
        foreach ($changedPath in Get-NulSeparatedPaths -Output $changedResult.Output) { $allLeftPaths.Add($changedPath) }
        foreach ($leftOnlyPath in Get-NulSeparatedPaths -Output $leftOnlyResult.Output) {
            if (Test-Path -LiteralPath (Join-Path $RepoPath $leftOnlyPath)) { $allLeftPaths.Add($leftOnlyPath) }
        }
        if ($allLeftPaths.Count -gt 0) {
            $leftTreeStashMessage = 'mirror return {0}: tree of {1} at {2}' -f (Get-Date -Format 'yyyy-MM-dd'), $leftCheckoutName, $leftTip
            $pathspecFile = $null
            try {
                $pathspecFile = New-TemporaryFile
                $pathspecText = (($allLeftPaths | Select-Object -Unique | ForEach-Object { ":(literal)$_" }) -join "`0") + "`0"
                [System.IO.File]::WriteAllText($pathspecFile.FullName, $pathspecText, [System.Text.UTF8Encoding]::new($false))
                $stashResult = Invoke-Git -Arguments @('stash', 'push', '--all', '-m', $leftTreeStashMessage, "--pathspec-from-file=$($pathspecFile.FullName)", '--pathspec-file-nul')
            }
            catch {
                $stashResult = [pscustomobject]@{ ExitCode = 1; Output = $_.Exception.Message }
            }
            finally {
                if ($pathspecFile) {
                    Remove-Item -LiteralPath $pathspecFile.FullName -Force -ErrorAction SilentlyContinue
                }
            }
            if ($stashResult.ExitCode -ne 0) {
                $failure = "stashing the tree of $leftCheckoutName failed: $($stashResult.Output)"
            }
            else {
                $leftTreeNote = "its tree is stashed as '$leftTreeStashMessage'"
            }
        }
    }
    if ($failure) {
        $restoreArguments = if ($LeftBranch) { @('symbolic-ref', 'HEAD', "refs/heads/$LeftBranch") } else { @('update-ref', '--no-deref', 'HEAD', $leftTip) }
        $restoreResult = Invoke-Git -Arguments $restoreArguments
        $indexResult = if ($resetResult.ExitCode -eq 0) { Invoke-Git -Arguments @('reset', '-q') } else { $restoreResult }
        $restoreNote = if ($restoreResult.ExitCode -eq 0 -and $indexResult.ExitCode -eq 0) { "HEAD and index are back on $leftCheckoutName at $leftTip" } else { "putting HEAD back on $leftCheckoutName at $leftTip also failed: $($restoreResult.Output) $($indexResult.Output)" }
        Write-SyncLog -Level 'ERROR' -Message "mirror return failed, $failure; $restoreNote"
        if ($restoreResult.ExitCode -eq 0 -and $indexResult.ExitCode -eq 0) {
            Complete-MirrorMove
        }
        exit 1
    }
    Complete-MirrorMove
    Write-SyncLog -Level 'MIRROR' -Message "left $leftCheckoutName at $leftTip; HEAD is on $Branch and $leftTreeNote"
}

function Get-NulSeparatedPaths {
    param(
        [Parameter(Mandatory)]
        [AllowEmptyString()]
        [string]$Output
    )
    return @($Output -split "`0" | Where-Object { $_ })
}

function Get-CopiedCommit {
    <#
      Returns the newest commit between the two tips that another process has
      already copied files in from, or nothing when no file was copied. A file
      counts as copied when git reports it changed or untracked and its content
      equals the version one of those commits gave it. Files still waiting for
      their copy and files that match no commit never hold the answer back.
      Commits on the first-parent line come first, and the other commits count
      when none of those match, because a merge can move old tips off that line.
    #>
    param(
        [Parameter(Mandatory)]
        [string]$LocalTip,
        [Parameter(Mandatory)]
        [string]$RemoteRef
    )
    $changedOutput = Invoke-GitOrExit -Arguments @('diff', '--name-only', '--no-renames', '-z', $LocalTip) `
        -FailureMessage 'cannot list the changed files' -FailureExitCode 1
    $untrackedOutput = Invoke-GitOrExit -Arguments @('ls-files', '--others', '--exclude-standard', '-z') `
        -FailureMessage 'cannot list the untracked files' -FailureExitCode 1
    $allLocalPaths = [System.Collections.Generic.HashSet[string]]::new(
        [string[]](@(Get-NulSeparatedPaths -Output $changedOutput) + @(Get-NulSeparatedPaths -Output $untrackedOutput)))
    if ($allLocalPaths.Count -eq 0) {
        return
    }

    foreach ($walkArguments in @('--first-parent'), @()) {
        $historyOutput = Invoke-GitOrExit -Arguments (@('log') + $walkArguments + @('--topo-order', '--ancestry-path', '-m', '--reverse', '--raw', '--no-abbrev', '--no-renames', '-z', '--format=commit %H', "$LocalTip..$RemoteRef")) `
            -FailureMessage 'cannot list the commits after the local tip' -FailureExitCode 1
        $allCommits = [System.Collections.Generic.List[string]]::new()
        $firstCommitByVersion = [System.Collections.Generic.Dictionary[string, int]]::new()
        $allCandidatePaths = [System.Collections.Generic.HashSet[string]]::new()
        $newBlob = $null
        foreach ($token in $historyOutput -split "`0") {
            if ($newBlob) {
                if ($allLocalPaths.Contains($token)) {
                    [void]$allCandidatePaths.Add($token)
                    [void]$firstCommitByVersion.TryAdd("$newBlob $token", $allCommits.Count - 1)
                }
                $newBlob = $null
            }
            elseif ($token -match '^\s*commit ([0-9a-f]+)\s*$') {
                $allCommits.Add($Matches[1])
            }
            elseif ($token -match '^\s*:\d+ \d+ [0-9a-f]+ ([0-9a-f]+) \w+$') {
                $newBlob = $Matches[1]
            }
        }

        $allPresentPaths = @($allCandidatePaths | Where-Object { Test-Path -LiteralPath (Join-Path $RepoPath $_) -PathType Leaf })
        $diskBlobByPath = [System.Collections.Generic.Dictionary[string, string]]::new()
        if ($allPresentPaths.Count -gt 0) {
            $allDiskBlobs = @($allPresentPaths | & $script:gitPath -C $RepoPath hash-object --stdin-paths 2>$null)
            if ($LASTEXITCODE -ne 0 -or $allDiskBlobs.Count -ne $allPresentPaths.Count) {
                Write-SyncLog -Level 'ERROR' -Message "cannot hash the files on disk: git hashed $($allDiskBlobs.Count) of $($allPresentPaths.Count)"
                exit 1
            }
            for ($index = 0; $index -lt $allPresentPaths.Count; $index++) {
                $diskBlobByPath[$allPresentPaths[$index]] = $allDiskBlobs[$index]
            }
        }

        $newestCopied = -1
        foreach ($path in $allCandidatePaths) {
            $diskBlob = if ($diskBlobByPath.ContainsKey($path)) { $diskBlobByPath[$path] } else { '0' * $LocalTip.Length }
            $commitIndex = 0
            if ($firstCommitByVersion.TryGetValue("$diskBlob $path", [ref]$commitIndex)) {
                $newestCopied = [Math]::Max($newestCopied, $commitIndex)
            }
        }
        if ($newestCopied -ge 0) {
            return $allCommits[$newestCopied]
        }
    }
}

function Invoke-AdoptCopiedTree {
    <#
      Moves HEAD and the index of a mirror whose files are refreshed by copy to
      the newest commit the copies came from. The mixed reset writes no files,
      so the tree never falls back to older content while programs run from it.
      A file that still differs afterwards stays on disk as a tracked change,
      and a file that commit deleted stays until the copying process removes it.
      Returns false when no file was copied in, and exits 3 on staged changes.
      An index that equals a newer remote commit is no staged change: an
      earlier adoption stopped after it wrote the index and before HEAD moved.
    #>
    param(
        [Parameter(Mandatory)]
        [string]$LocalTip,
        [Parameter(Mandatory)]
        [string]$RemoteRef
    )
    $copiedCommit = Get-CopiedCommit -LocalTip $LocalTip -RemoteRef $RemoteRef
    if (-not $copiedCommit) {
        return $false
    }
    $stagedResult = Invoke-Git -Arguments @('diff', '--cached', '--quiet')
    $indexTree = Invoke-Git -Arguments @('write-tree')
    $allRemoteTrees = Invoke-Git -Arguments @('log', '--format=%T', "$LocalTip..$RemoteRef")
    if ($stagedResult.ExitCode -ne 0 -and $indexTree.Output -notin ($allRemoteTrees.Output -split "`r?`n")) {
        Write-SyncLog -Level 'SKIP' -Message 'adopt refused: the index holds staged changes'
        exit 3
    }
    $null = Invoke-GitOrExit -Arguments @('reset', '-q', $copiedCommit) `
        -FailureMessage "adopting $copiedCommit failed" -FailureExitCode 1
    $differResult = Invoke-Git -Arguments @('diff', '--name-only', '--no-renames', '-z')
    $deletedResult = Invoke-Git -Arguments @('diff', '--name-only', '--no-renames', '-z', '--diff-filter=D', $LocalTip, $copiedCommit)
    $allDifferingPaths = @(Get-NulSeparatedPaths -Output $differResult.Output) +
        @(Get-NulSeparatedPaths -Output $deletedResult.Output | Where-Object { Test-Path -LiteralPath (Join-Path $RepoPath $_) -PathType Leaf })
    $behindCount = Get-GitDecoration -Arguments @('rev-list', '--count', "$copiedCommit..$RemoteRef") -Placeholder '?'
    $subject = Get-GitDecoration -Arguments @('log', '-1', '--format=%h %s') -Placeholder '<subject unavailable>'
    $shownPaths = ($allDifferingPaths | Select-Object -First 20) -join '; '
    Write-SyncLog -Level 'OK' -Message "$Branch $LocalTip -> $copiedCommit adopted without writing files, $behindCount commit(s) behind $RemoteRef | $subject"
    if ($allDifferingPaths.Count -gt 0) {
        Write-SyncLog -Level 'INFO' -Message "$($allDifferingPaths.Count) file(s) left as they are, still waiting for their copy or edited here: $shownPaths"
    }
    return $true
}

function Invoke-MirrorRealign {
    <#
      Moves a mirror whose history diverged from the remote onto the remote
      tip. A rewritten remote history leaves a mirror with commits the remote
      no longer holds, and a fast-forward can never reach it again.

      The old tip is kept under refs/mirror-backup/ first. A mixed reset then
      moves HEAD and the index to the remote tip and writes no files. Every
      tracked file that still differs from the remote is stashed, which puts the
      remote content in its place and keeps the old content in the stash list.
      Untracked files stay. A failure after the reset puts HEAD back on the old
      tip, so the next run meets the same state and tries again.
    #>
    param(
        [Parameter(Mandatory)]
        [string]$LocalTip,
        [Parameter(Mandatory)]
        [string]$RemoteRef
    )
    $stagedResult = Invoke-Git -Arguments @('diff', '--cached', '--quiet')
    if ($stagedResult.ExitCode -ne 0) {
        Write-SyncLog -Level 'ERROR' -Message 'realign skipped: the index holds staged changes'
        return $false
    }
    $backupRef = 'refs/mirror-backup/{0}-{1}' -f (Get-Date -Format 'yyyy-MM-dd'), $LocalTip.Substring(0, 12)
    $backupResult = Invoke-Git -Arguments @('update-ref', $backupRef, $LocalTip)
    if ($backupResult.ExitCode -ne 0) {
        Write-SyncLog -Level 'ERROR' -Message "realign skipped: cannot keep the old tip under ${backupRef}: $($backupResult.Output)"
        return $false
    }
    $null = Invoke-GitOrExit -Arguments @('update-ref', $script:unfinishedMoveRef, $LocalTip) `
        -FailureMessage 'cannot record the mirror realign' -FailureExitCode 1
    $resetResult = Invoke-Git -Arguments @('reset', '-q', $RemoteRef)
    if ($resetResult.ExitCode -ne 0) {
        Write-SyncLog -Level 'ERROR' -Message "realign skipped: mixed reset failed: $($resetResult.Output)"
        Complete-MirrorMove
        return $false
    }
    $differResult = Invoke-Git -Arguments @('diff', '--name-only', '--no-renames', '-z')
    $stashNote = 'every tracked file already matched'
    $failure = if ($differResult.ExitCode -ne 0) { "cannot list the files that differ: $($differResult.Output)" }
    if (-not $failure) {
        $allDifferingPaths = @(Get-NulSeparatedPaths -Output $differResult.Output)
        if ($allDifferingPaths.Count -gt 0) {
            $realignStashMessage = 'mirror realign {0}: tree before moving {1} to {2}' -f (Get-Date -Format 'yyyy-MM-dd'), $LocalTip, $RemoteRef
            $stashResult = Invoke-Git -Arguments @('stash', 'push', '-m', $realignStashMessage)
            if ($stashResult.ExitCode -ne 0) {
                $failure = "stashing $($allDifferingPaths.Count) differing file(s) failed: $($stashResult.Output)"
            }
            else {
                $stashNote = "$($allDifferingPaths.Count) differing file(s) are stashed as '$realignStashMessage'"
            }
        }
    }
    if ($failure) {
        $revertResult = Invoke-Git -Arguments @('reset', '-q', $LocalTip)
        $revertNote = if ($revertResult.ExitCode -eq 0) { "HEAD is back at $LocalTip" } else { "putting HEAD back at $LocalTip also failed: $($revertResult.Output)" }
        Write-SyncLog -Level 'ERROR' -Message "realign failed, $failure; $revertNote"
        if ($revertResult.ExitCode -eq 0) {
            Complete-MirrorMove
        }
        return $false
    }
    Complete-MirrorMove
    Write-SyncLog -Level 'MIRROR' -Message "realigned onto ${RemoteRef}: old tip $LocalTip is kept as $backupRef; $stashNote"
    return $true
}

function Test-SpentStash {
    <#
      A stash entry is spent when restoring it would change nothing: every
      path its work tree and its index changed against its base already holds
      the same content, or the same absence, at HEAD. An entry with an
      untracked-files part, or one whose parents cannot be read, is never spent.
    #>
    param(
        [Parameter(Mandatory)]
        [string]$StashCommit,
        [Parameter(Mandatory)]
        [string]$HeadCommit
    )
    $parentResult = Invoke-Git -Arguments @('rev-list', '--parents', '-n', '1', $StashCommit)
    $allParents = @(-split $parentResult.Output | Select-Object -Skip 1)
    if ($parentResult.ExitCode -ne 0 -or $allParents.Count -ne 2) {
        return $false
    }
    foreach ($recordedCommit in @($StashCommit, $allParents[1])) {
        $changedResult = Invoke-Git -Arguments @('diff', '--name-only', '--no-renames', '-z', $allParents[0], $recordedCommit) -KeepWhitespace
        $headDiffResult = Invoke-Git -Arguments @('diff', '--name-only', '--no-renames', '-z', $HeadCommit, $recordedCommit) -KeepWhitespace
        if ($changedResult.ExitCode -ne 0 -or $headDiffResult.ExitCode -ne 0) {
            return $false
        }
        $allHeadDifferingPaths = [System.Collections.Generic.HashSet[string]]::new([string[]]@(Get-NulSeparatedPaths -Output $headDiffResult.Output))
        foreach ($changedPath in Get-NulSeparatedPaths -Output $changedResult.Output) {
            if ($allHeadDifferingPaths.Contains($changedPath)) {
                return $false
            }
        }
    }
    return $true
}

function Remove-StashEntry {
    <#
      Drops one stash entry by its commit. The stash list is read again right
      before the drop, because another process may have pushed or dropped an
      entry and moved every index. When the entry that git reports dropped is
      not the one asked for, that entry is stored back under its own subject,
      and the run exits 1 when that store fails.
    #>
    param(
        [Parameter(Mandatory)]
        [string]$StashCommit
    )
    $listResult = Invoke-Git -Arguments @('stash', 'list', '--format=%gd %H')
    if ($listResult.ExitCode -ne 0) {
        return $false
    }
    $matchingLine = @($listResult.Output -split "`r?`n" | Where-Object { $_.EndsWith(" $StashCommit") }) | Select-Object -First 1
    if (-not $matchingLine) {
        return $false
    }
    $selector = $matchingLine.Substring(0, $matchingLine.Length - $StashCommit.Length - 1)
    $dropResult = Invoke-Git -Arguments @('stash', 'drop', $selector)
    if ($dropResult.ExitCode -ne 0) {
        return $false
    }
    if ($dropResult.Output -match '\(([0-9a-f]{40,64})\)' -and $Matches[1] -ne $StashCommit) {
        $droppedCommit = $Matches[1]
        $droppedSubject = Get-GitDecoration -Arguments @('log', '-1', '--format=%s', $droppedCommit) -Placeholder 'restored after a stash index moved during a sync drop'
        $storeResult = Invoke-Git -Arguments @('stash', 'store', '-m', $droppedSubject, $droppedCommit)
        Write-SyncLog -Level 'ERROR' -Message "stash index moved during a drop; $droppedCommit was dropped in place of $StashCommit and storing it back exited $($storeResult.ExitCode): $($storeResult.Output)"
        if ($storeResult.ExitCode -ne 0) {
            exit 1
        }
        return $false
    }
    return $true
}

function Exit-SyncedRun {
    <#
      Ends a run that left the branch on the remote tip. Every pre-sync stash
      entry that is spent against the new HEAD is dropped, since it holds
      nothing the tree lacks. When more pre-sync entries than the cap still
      hold edits that differ from HEAD, the run exits 5, so a pile of stashes
      shows in the task history instead of growing in silence.
    #>
    $headResult = Invoke-Git -Arguments @('rev-parse', 'HEAD')
    $listResult = Invoke-Git -Arguments @('stash', 'list', '--format=%H %gs')
    if ($headResult.ExitCode -ne 0 -or $listResult.ExitCode -ne 0) {
        Write-SyncLog -Level 'ERROR' -Message "cannot read HEAD or the stash list to drop spent pre-sync stash entries: $($headResult.Output) $($listResult.Output)"
        exit 1
    }
    $headCommit = $headResult.Output
    $keptCount = 0
    foreach ($stashLine in @($listResult.Output -split "`r?`n" | Where-Object { $_ })) {
        $stashCommit, $stashSubject = $stashLine -split ' ', 2
        if ($stashSubject -notmatch '^On [^:]+: pre-sync stash ') {
            continue
        }
        if ((Test-SpentStash -StashCommit $stashCommit -HeadCommit $headCommit) -and (Remove-StashEntry -StashCommit $stashCommit)) {
            Write-SyncLog -Level 'STASH' -Message "dropped spent pre-sync stash entry $stashCommit; every file it held matches HEAD $headCommit"
            continue
        }
        $keptCount++
    }
    if ($keptCount -gt $script:maxKeptSyncStashes) {
        Write-SyncLog -Level 'ERROR' -Message "$keptCount pre-sync stash entries still differ from HEAD $headCommit (cap $($script:maxKeptSyncStashes)); inspect them with git stash list, then restore or drop each one"
        exit 5
    }
    exit 0
}

function Get-RunLockName {
    $lockPath = [System.IO.Path]::TrimEndingDirectorySeparator([System.IO.Path]::GetFullPath($RepoPath))
    $resolveLinkTarget = [System.IO.Directory].GetMethod('ResolveLinkTarget', [type[]]([string], [bool]))
    if ((Test-Path -LiteralPath $lockPath) -and ($null -ne $resolveLinkTarget)) {
        $finalTarget = [System.IO.Directory]::ResolveLinkTarget($lockPath, $true)
        if ($null -ne $finalTarget) {
            $lockPath = [System.IO.Path]::TrimEndingDirectorySeparator($finalTarget.FullName)
        }
    }
    $pathBytes = [System.Text.Encoding]::UTF8.GetBytes($lockPath.ToLowerInvariant())
    $pathHash = [System.Convert]::ToHexString([System.Security.Cryptography.SHA256]::HashData($pathBytes))
    return "Global\SyncRepoMain-$pathHash"
}

$runLock = [System.Threading.Mutex]::new($false, (Get-RunLockName))
try {
    $hasRunLock = $runLock.WaitOne(0)
}
catch [System.Threading.AbandonedMutexException] {
    $hasRunLock = $true
}
if (-not $hasRunLock) {
    Write-SyncLog -Level 'SKIP' -Message "another sync of $RepoPath is still running"
    exit 3
}

$env:GIT_TERMINAL_PROMPT = '0'
$env:GCM_INTERACTIVE = 'never'
try {
    [Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
}
catch {
    Write-SyncLog -Level 'WARN' -Message "cannot read git output as UTF-8: $($_.Exception.Message)"
}

try {
    if (-not (Test-Path -LiteralPath $RepoPath)) {
        Write-SyncLog -Level 'ERROR' -Message "repo path missing: $RepoPath"
        exit 2
    }

    $script:gitPath = Get-GitExecutable

    $currentBranch = Invoke-GitOrExit -Arguments @('branch', '--show-current') `
        -FailureMessage 'cannot read current branch' -FailureExitCode 2
    if ($currentBranch -ne $Branch) {
        if (-not $Mirror) {
            Write-SyncLog -Level 'SKIP' -Message "checkout is '$currentBranch', not '$Branch' (remote=$Remote)"
            exit 3
        }
        Invoke-MirrorReturn -LeftBranch $currentBranch
    }
    elseif ($Mirror) {
        Resume-MirrorMove
    }

    $statusOutput = Invoke-GitOrExit -Arguments @('status', '--porcelain') `
        -FailureMessage 'status failed' -FailureExitCode 2
    $trackedDirtyLines = @($statusOutput -split "`r?`n" | Where-Object { $_.Trim() -and -not $_.StartsWith('??') })
    if ($trackedDirtyLines.Count -gt 0 -and -not $StashDirty) {
        Write-SyncLog -Level 'SKIP' -Message ("tracked changes present; refusing sync: " + ($trackedDirtyLines -join '; '))
        exit 3
    }

    $null = Invoke-GitOrExit -Arguments @('-c', 'http.lowSpeedLimit=1000', '-c', 'http.lowSpeedTime=60', 'fetch', $Remote, $Branch) `
        -FailureMessage "fetch $Remote $Branch failed" -FailureExitCode 1

    $tipOutput = Invoke-GitOrExit -Arguments @('rev-parse', $Branch, "$Remote/$Branch") `
        -FailureMessage 'rev-parse of branch tips failed' -FailureExitCode 2
    $tipLines = @($tipOutput -split "`r?`n" | Where-Object { $_.Trim() })
    if ($tipLines.Count -ne 2) {
        Write-SyncLog -Level 'ERROR' -Message "rev-parse returned $($tipLines.Count) tip(s), expected 2: $tipOutput"
        exit 2
    }
    $localTip = $tipLines[0].Trim()
    $remoteTip = $tipLines[1].Trim()

    if ($localTip -eq $remoteTip) {
        $remoteUrl = Get-GitDecoration -Arguments @('remote', 'get-url', $Remote) -Placeholder '<url unavailable>'
        Write-SyncLog -Level 'OK' -Message "already up to date at $localTip ($Remote/$Branch $remoteUrl)"
        Exit-SyncedRun
    }

    $ancestorResult = Invoke-Git -Arguments @('merge-base', '--is-ancestor', $Branch, "$Remote/$Branch")
    if ($ancestorResult.ExitCode -ne 0) {
        $countResult = Invoke-Git -Arguments @('rev-list', '--left-right', '--count', "${Branch}...${Remote}/${Branch}")
        if (-not $Mirror) {
            Write-SyncLog -Level 'ERROR' -Message "diverged from $Remote/$Branch (counts=$($countResult.Output)); fast-forward refused. local=$localTip remote=$remoteTip"
            exit 4
        }
        Write-SyncLog -Level 'MIRROR' -Message "diverged from $Remote/$Branch (counts=$($countResult.Output)); realigning the mirror. local=$localTip remote=$remoteTip"
        if (-not (Invoke-MirrorRealign -LocalTip $localTip -RemoteRef "$Remote/$Branch")) {
            exit 1
        }
        $subject = Get-GitDecoration -Arguments @('log', '-1', '--format=%h %s') -Placeholder '<subject unavailable>'
        Write-SyncLog -Level 'OK' -Message "$Branch $localTip -> $remoteTip realigned | $subject"
        Exit-SyncedRun
    }

    if ($Mirror -and (Invoke-AdoptCopiedTree -LocalTip $localTip -RemoteRef "$Remote/$Branch")) {
        Exit-SyncedRun
    }

    $didStash = $false
    if ($trackedDirtyLines.Count -gt 0) {
        $stashMessage = 'pre-sync stash {0}: uncommitted other-stream edits before ff to {1}/{2}' -f (Get-Date -Format 'yyyy-MM-dd'), $Remote, $Branch
        $stashResult = Invoke-Git -Arguments @('stash', 'push', '-m', $stashMessage)
        if ($stashResult.ExitCode -ne 0) {
            Write-SyncLog -Level 'ERROR' -Message "stash push failed; fast-forward abandoned: $($stashResult.Output)"
            exit 1
        }
        $didStash = $true
        Write-SyncLog -Level 'STASH' -Message ("stashed tracked changes as '" + $stashMessage + "' (left in stash list): " + ($trackedDirtyLines -join '; '))
    }

    $mergeResult = Invoke-Git -Arguments @('merge', '--ff-only', "$Remote/$Branch")
    if ($mergeResult.ExitCode -ne 0) {
        Write-SyncLog -Level 'ERROR' -Message "merge --ff-only failed: $($mergeResult.Output)"
        if ($didStash) {
            $popResult = Invoke-Git -Arguments @('stash', 'pop')
            if ($popResult.ExitCode -ne 0) {
                Write-SyncLog -Level 'ERROR' -Message ("stash pop failed after the failed fast-forward; the edits are still stashed as '" + $stashMessage + "' — recover them with git stash list and git stash pop: " + $popResult.Output)
                exit 1
            }
            Write-SyncLog -Level 'OK' -Message "restored the stashed edits to the working tree after the failed fast-forward"
        }
        exit 1
    }

    $subject = Get-GitDecoration -Arguments @('log', '-1', '--format=%h %s') -Placeholder '<subject unavailable>'
    $remoteUrl = Get-GitDecoration -Arguments @('remote', 'get-url', $Remote) -Placeholder '<url unavailable>'
    Write-SyncLog -Level 'OK' -Message "$Branch $localTip -> $remoteTip | $subject | $Remote/$Branch $remoteUrl"
    Exit-SyncedRun
}
catch {
    Write-SyncLog -Level 'ERROR' -Message $_.Exception.Message
    exit 1
}
