Set-StrictMode -Version Latest

BeforeAll {
    $scriptUnderTest = Join-Path (Split-Path -Parent $PSScriptRoot) 'Sync-RepoMain.ps1'

    function Invoke-TestGit {
        param(
            [string]$RepoPath,
            [string[]]$Arguments
        )
        $output = & git -C $RepoPath -c user.name=tester -c user.email=tester@example.com -c core.autocrlf=false @Arguments 2>&1
        if ($LASTEXITCODE -ne 0) {
            throw "git $($Arguments -join ' ') failed: $output"
        }
        return ($output | Out-String).Trim()
    }

    function Write-TestFile {
        param(
            [string]$RepoPath,
            [string]$RelativePath,
            [string]$Content
        )
        [System.IO.File]::WriteAllText((Join-Path $RepoPath $RelativePath), $Content)
    }

    function New-MirrorBehindRemote {
        <#
          Builds a bare remote plus a mirror clone one commit behind it. The
          remote's newer commit edits tracked.txt and adds added.txt. With
          -WithUntouched, the first commit also holds untouched.txt, which the
          newer commit leaves alone. With -WithRemoved, the first commit also
          holds removed.txt, which the newer commit deletes.
        #>
        param(
            [string]$Name,
            [switch]$WithUntouched,
            [switch]$WithRemoved
        )
        $rootPath = Join-Path $TestDrive $Name
        $remotePath = Join-Path $rootPath 'remote.git'
        $authorPath = Join-Path $rootPath 'author'
        $mirrorPath = Join-Path $rootPath 'mirror'
        New-Item -ItemType Directory -Force -Path $remotePath, $authorPath | Out-Null

        Invoke-TestGit -RepoPath $remotePath -Arguments @('init', '-q', '--bare', '-b', 'main') | Out-Null
        Invoke-TestGit -RepoPath $authorPath -Arguments @('init', '-q', '-b', 'main') | Out-Null
        Write-TestFile -RepoPath $authorPath -RelativePath 'tracked.txt' -Content "old`n"
        if ($WithUntouched) {
            Write-TestFile -RepoPath $authorPath -RelativePath 'untouched.txt' -Content "untouched`n"
        }
        if ($WithRemoved) {
            Write-TestFile -RepoPath $authorPath -RelativePath 'removed.txt' -Content "removed`n"
        }
        Invoke-TestGit -RepoPath $authorPath -Arguments @('add', '-A') | Out-Null
        Invoke-TestGit -RepoPath $authorPath -Arguments @('commit', '-q', '-m', 'first') | Out-Null
        Invoke-TestGit -RepoPath $authorPath -Arguments @('remote', 'add', 'origin', $remotePath) | Out-Null
        Invoke-TestGit -RepoPath $authorPath -Arguments @('push', '-q', 'origin', 'main') | Out-Null

        & git -c core.autocrlf=false clone -q $remotePath $mirrorPath 2>&1 | Out-Null
        Invoke-TestGit -RepoPath $mirrorPath -Arguments @('config', 'core.autocrlf', 'false') | Out-Null
        $oldTip = Invoke-TestGit -RepoPath $mirrorPath -Arguments @('rev-parse', 'HEAD')

        Write-TestFile -RepoPath $authorPath -RelativePath 'tracked.txt' -Content "new`n"
        Write-TestFile -RepoPath $authorPath -RelativePath 'added.txt' -Content "added`n"
        if ($WithRemoved) {
            Remove-Item -LiteralPath (Join-Path $authorPath 'removed.txt')
        }
        Invoke-TestGit -RepoPath $authorPath -Arguments @('add', '-A') | Out-Null
        Invoke-TestGit -RepoPath $authorPath -Arguments @('commit', '-q', '-m', 'second') | Out-Null
        Invoke-TestGit -RepoPath $authorPath -Arguments @('push', '-q', 'origin', 'main') | Out-Null
        $remoteTip = Invoke-TestGit -RepoPath $authorPath -Arguments @('rev-parse', 'HEAD')

        return [pscustomobject]@{
            MirrorPath = $mirrorPath
            LogPath    = Join-Path $rootPath 'sync.log'
            OldTip     = $oldTip
            RemoteTip  = $remoteTip
        }
    }

    function Invoke-SyncScript {
        param([pscustomobject]$Fixture)
        & pwsh -NoProfile -File $scriptUnderTest -RepoPath $Fixture.MirrorPath -StashDirty -LogPath $Fixture.LogPath | Out-Null
        return $LASTEXITCODE
    }

    function Invoke-MirrorSyncScript {
        param([pscustomobject]$Fixture)
        & pwsh -NoProfile -File $scriptUnderTest -RepoPath $Fixture.MirrorPath -StashDirty -Mirror -LogPath $Fixture.LogPath | Out-Null
        return $LASTEXITCODE
    }

    function Switch-MirrorToFeatureBranch {
        <#
          Leaves the mirror on a feature branch whose commit edits tracked.txt,
          the way a session that checked out a pull request in the mirror does.
        #>
        param([pscustomobject]$Fixture)
        Invoke-TestGit -RepoPath $Fixture.MirrorPath -Arguments @('switch', '-q', '-c', 'feature') | Out-Null
        Write-TestFile -RepoPath $Fixture.MirrorPath -RelativePath 'tracked.txt' -Content "feature`n"
        Invoke-TestGit -RepoPath $Fixture.MirrorPath -Arguments @('commit', '-q', '-am', 'feature edit') | Out-Null
        return Invoke-TestGit -RepoPath $Fixture.MirrorPath -Arguments @('rev-parse', 'HEAD')
    }

    function New-MirrorDivergedFromRemote {
        <#
          Builds the mirror from New-MirrorBehindRemote, then commits local-only.txt
          on the mirror's main. The mirror then holds a commit the remote lacks and
          misses the remote's newer commit, the way a mirror looks after the remote
          history was rewritten.
        #>
        param([string]$Name)
        $fixture = New-MirrorBehindRemote -Name $Name
        Write-TestFile -RepoPath $fixture.MirrorPath -RelativePath 'local-only.txt' -Content "local commit`n"
        Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('add', '-A') | Out-Null
        Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('commit', '-q', '-m', 'local only') | Out-Null
        $localTip = Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('rev-parse', 'HEAD')
        $fixture | Add-Member -NotePropertyName LocalTip -NotePropertyValue $localTip
        return $fixture
    }
}

Describe 'Sync-RepoMain' {
    It 'skips a mirror left on another branch when -Mirror is absent' {
        $fixture = New-MirrorBehindRemote -Name 'feature-no-mirror'
        $featureTip = Switch-MirrorToFeatureBranch -Fixture $fixture

        $exitCode = Invoke-SyncScript -Fixture $fixture

        $exitCode | Should -Be 3
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('rev-parse', 'HEAD')) | Should -Be $featureTip
    }

    It 'returns a mirror left on another branch to main and fast-forwards it with -Mirror' {
        $fixture = New-MirrorBehindRemote -Name 'feature-mirror'
        $featureTip = Switch-MirrorToFeatureBranch -Fixture $fixture

        $exitCode = Invoke-MirrorSyncScript -Fixture $fixture

        $exitCode | Should -Be 0
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('branch', '--show-current')) | Should -Be 'main'
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('rev-parse', 'HEAD')) | Should -Be $fixture.RemoteTip
        [System.IO.File]::ReadAllText((Join-Path $fixture.MirrorPath 'tracked.txt')) | Should -Be "new`n"
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('status', '--porcelain')) | Should -BeNullOrEmpty
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('rev-parse', 'feature')) | Should -Be $featureTip
        (Get-Content -LiteralPath $fixture.LogPath -Raw) | Should -Match "left branch 'feature' at $featureTip"
    }

    It 'fast-forwards a clean mirror that is behind the remote' {
        $fixture = New-MirrorBehindRemote -Name 'clean-behind'

        $exitCode = Invoke-SyncScript -Fixture $fixture

        $exitCode | Should -Be 0
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('rev-parse', 'HEAD')) | Should -Be $fixture.RemoteTip
    }

    It 'adopts the remote tip when copied files already match the remote' {
        $fixture = New-MirrorBehindRemote -Name 'copied-match'
        Write-TestFile -RepoPath $fixture.MirrorPath -RelativePath 'tracked.txt' -Content "new`n"
        Write-TestFile -RepoPath $fixture.MirrorPath -RelativePath 'added.txt' -Content "added`n"

        $exitCode = Invoke-MirrorSyncScript -Fixture $fixture

        $exitCode | Should -Be 0
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('rev-parse', 'HEAD')) | Should -Be $fixture.RemoteTip
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('status', '--porcelain')) | Should -BeNullOrEmpty
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('stash', 'list')) | Should -BeNullOrEmpty
    }

    It 'adopts the copied commit and keeps a file whose content matches no commit' {
        $fixture = New-MirrorBehindRemote -Name 'copied-differs'
        Write-TestFile -RepoPath $fixture.MirrorPath -RelativePath 'tracked.txt' -Content "new`n"
        Write-TestFile -RepoPath $fixture.MirrorPath -RelativePath 'added.txt' -Content "local only`n"

        $exitCode = Invoke-MirrorSyncScript -Fixture $fixture

        $exitCode | Should -Be 0
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('rev-parse', 'HEAD')) | Should -Be $fixture.RemoteTip
        [System.IO.File]::ReadAllText((Join-Path $fixture.MirrorPath 'added.txt')) | Should -Be "local only`n"
        [System.IO.File]::ReadAllText((Join-Path $fixture.MirrorPath 'tracked.txt')) | Should -Be "new`n"
    }

    It 'adopts copied files that match the remote without stashing them while git cannot write AUTO_MERGE' {
        $fixture = New-MirrorBehindRemote -Name 'copied-match-locked'
        Write-TestFile -RepoPath $fixture.MirrorPath -RelativePath 'tracked.txt' -Content "new`n"
        Write-TestFile -RepoPath $fixture.MirrorPath -RelativePath 'added.txt' -Content "added`n"
        Write-TestFile -RepoPath $fixture.MirrorPath -RelativePath '.git/AUTO_MERGE.lock' -Content ''

        $exitCode = Invoke-MirrorSyncScript -Fixture $fixture

        $exitCode | Should -Be 0
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('rev-parse', 'HEAD')) | Should -Be $fixture.RemoteTip
        [System.IO.File]::ReadAllText((Join-Path $fixture.MirrorPath 'tracked.txt')) | Should -Be "new`n"
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('stash', 'list')) | Should -BeNullOrEmpty
    }

    It 'adopts copied files and leaves a local edit on another file in place' {
        $fixture = New-MirrorBehindRemote -Name 'local-edit-untouched' -WithUntouched
        Write-TestFile -RepoPath $fixture.MirrorPath -RelativePath 'tracked.txt' -Content "new`n"
        Write-TestFile -RepoPath $fixture.MirrorPath -RelativePath 'added.txt' -Content "added`n"
        Write-TestFile -RepoPath $fixture.MirrorPath -RelativePath 'untouched.txt' -Content "local edit`n"

        $exitCode = Invoke-MirrorSyncScript -Fixture $fixture

        $exitCode | Should -Be 0
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('stash', 'list')) | Should -BeNullOrEmpty
        [System.IO.File]::ReadAllText((Join-Path $fixture.MirrorPath 'untouched.txt')) | Should -Be "local edit`n"
    }

    It 'adopts copied files while a file the remote deleted is still on disk' {
        $fixture = New-MirrorBehindRemote -Name 'deleted-left-behind' -WithRemoved
        Write-TestFile -RepoPath $fixture.MirrorPath -RelativePath 'tracked.txt' -Content "new`n"
        Write-TestFile -RepoPath $fixture.MirrorPath -RelativePath 'added.txt' -Content "added`n"

        $exitCode = Invoke-MirrorSyncScript -Fixture $fixture

        $exitCode | Should -Be 0
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('stash', 'list')) | Should -BeNullOrEmpty
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('rev-parse', 'HEAD')) | Should -Be $fixture.RemoteTip
    }

    It 'stashes and fast-forwards a dirty mirror when the remote moved ahead by an empty commit' {
        $fixture = New-MirrorBehindRemote -Name 'empty-advance'
        Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('fetch', '-q', 'origin') | Out-Null
        Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('merge', '-q', '--ff-only', 'origin/main') | Out-Null
        $remotePath = Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('remote', 'get-url', 'origin')
        $authorPath = Join-Path (Split-Path -Parent $remotePath) 'author'
        Invoke-TestGit -RepoPath $authorPath -Arguments @('commit', '-q', '--allow-empty', '-m', 'empty') | Out-Null
        Invoke-TestGit -RepoPath $authorPath -Arguments @('push', '-q', 'origin', 'main') | Out-Null
        $emptyTip = Invoke-TestGit -RepoPath $authorPath -Arguments @('rev-parse', 'HEAD')
        Write-TestFile -RepoPath $fixture.MirrorPath -RelativePath 'tracked.txt' -Content "local edit`n"

        $exitCode = Invoke-MirrorSyncScript -Fixture $fixture

        $exitCode | Should -Be 0
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('rev-parse', 'HEAD')) | Should -Be $emptyTip
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('stash', 'list')) | Should -Match 'pre-sync stash'
    }

    It 'refuses a diverged tree with exit 4 when -Mirror is absent' {
        $fixture = New-MirrorDivergedFromRemote -Name 'diverged-no-mirror'

        $exitCode = Invoke-SyncScript -Fixture $fixture

        $exitCode | Should -Be 4
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('rev-parse', 'HEAD')) | Should -Be $fixture.LocalTip
    }

    It 'realigns a diverged mirror onto the remote tip and stashes a tracked file that differs' {
        $fixture = New-MirrorDivergedFromRemote -Name 'diverged-mirror'
        Write-TestFile -RepoPath $fixture.MirrorPath -RelativePath 'tracked.txt' -Content "local edit`n"
        $backupRef = 'refs/mirror-backup/{0}-{1}' -f (Get-Date -Format 'yyyy-MM-dd'), $fixture.LocalTip.Substring(0, 12)

        $exitCode = Invoke-MirrorSyncScript -Fixture $fixture

        $exitCode | Should -Be 0
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('rev-parse', 'HEAD')) | Should -Be $fixture.RemoteTip
        [System.IO.File]::ReadAllText((Join-Path $fixture.MirrorPath 'tracked.txt')) | Should -Be "new`n"
        [System.IO.File]::ReadAllText((Join-Path $fixture.MirrorPath 'added.txt')) | Should -Be "added`n"
        [System.IO.File]::ReadAllText((Join-Path $fixture.MirrorPath 'local-only.txt')) | Should -Be "local commit`n"
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('rev-parse', $backupRef)) | Should -Be $fixture.LocalTip
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('stash', 'list')) | Should -Match 'mirror realign'
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('show', 'stash@{0}:tracked.txt')) | Should -Be 'local edit'
    }

    It 'keeps the old tip when the index holds staged changes during a realign' {
        $fixture = New-MirrorDivergedFromRemote -Name 'diverged-staged'
        Write-TestFile -RepoPath $fixture.MirrorPath -RelativePath 'tracked.txt' -Content "staged edit`n"
        Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('add', 'tracked.txt') | Out-Null

        $exitCode = Invoke-MirrorSyncScript -Fixture $fixture

        $exitCode | Should -Be 1
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('rev-parse', 'HEAD')) | Should -Be $fixture.LocalTip
        (Get-Content -LiteralPath $fixture.LogPath -Raw) | Should -Match 'realign skipped: the index holds staged changes'
    }

    It 'skips without fetching while another sync of the same repo holds the run lock' {
        $fixture = New-MirrorBehindRemote -Name 'lock-held'
        $lockPath = [System.IO.Path]::TrimEndingDirectorySeparator([System.IO.Path]::GetFullPath($fixture.MirrorPath))
        $pathBytes = [System.Text.Encoding]::UTF8.GetBytes($lockPath.ToLowerInvariant())
        $lockName = 'Global\SyncRepoMain-' + [System.Convert]::ToHexString([System.Security.Cryptography.SHA256]::HashData($pathBytes))
        $readyPath = Join-Path $TestDrive 'lock-ready'
        $holderCommand = "`$lock = [System.Threading.Mutex]::new(`$true, '$lockName'); Set-Content -LiteralPath '$readyPath' -Value ready; Start-Sleep -Seconds 30"
        $holder = Start-Process pwsh -ArgumentList '-NoProfile', '-Command', $holderCommand -PassThru
        try {
            $deadline = (Get-Date).AddSeconds(20)
            while (-not (Test-Path -LiteralPath $readyPath) -and (Get-Date) -lt $deadline) {
                Start-Sleep -Milliseconds 200
            }

            $exitCode = Invoke-SyncScript -Fixture $fixture
        }
        finally {
            Stop-Process -Id $holder.Id -Force -ErrorAction SilentlyContinue
        }

        $exitCode | Should -Be 3
        (Invoke-TestGit -RepoPath $fixture.MirrorPath -Arguments @('rev-parse', 'HEAD')) | Should -Be $fixture.OldTip
        (Get-Content -LiteralPath $fixture.LogPath -Raw) | Should -Match 'still running'
    }
}
