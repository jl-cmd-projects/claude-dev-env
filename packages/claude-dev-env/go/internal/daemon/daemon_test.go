package daemon

import (
	"encoding/json"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

func TestServerRoundTripUnixAndTCP(t *testing.T) {
	for _, tc := range []struct {
		name   string
		useTCP bool
	}{
		{name: "unix", useTCP: false},
		{name: "tcp_auth", useTCP: true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			stateDir := t.TempDir()
			srv := &Server{
				StateDir:    stateDir,
				UseTCP:      tc.useTCP,
				IdleTimeout: 5 * time.Second,
				Handler: func(req Request) Response {
					return Response{
						ExitCode: 0,
						Stdout:   req.Runtime + ":" + req.Event + "\n",
					}
				},
			}
			ep, err := srv.Start()
			if err != nil {
				t.Fatalf("Start failed: %v", err)
			}
			done := make(chan error, 1)
			go func() { done <- srv.Serve() }()
			defer func() {
				srv.Stop()
				<-done
			}()

			pingResp, err := Call(stateDir, Request{Action: "ping"}, time.Second)
			if err != nil || pingResp.Stdout != "pong\n" {
				t.Fatalf("ping failed: resp=%+v err=%v", pingResp, err)
			}

			resp, err := Call(stateDir, Request{
				Runtime: "claude",
				Event:   "PreToolUse",
				Payload: json.RawMessage(`{"tool_name":"Bash"}`),
			}, time.Second)
			if err != nil {
				t.Fatalf("Call failed: %v", err)
			}
			if resp.ExitCode != 0 || resp.Stdout != "claude:PreToolUse\n" {
				t.Fatalf("unexpected response: %+v", resp)
			}

			if tc.useTCP {
				badEp := ep
				badEp.Token = "wrong-token"
				badResp, err := CallEndpoint(badEp, Request{Action: "ping"}, time.Second)
				if err != nil {
					t.Fatalf("CallEndpoint error: %v", err)
				}
				if badResp.ExitCode != 1 || badResp.Stderr != "unauthorized" {
					t.Fatalf("expected unauthorized, got %+v", badResp)
				}
			}
		})
	}
}

func TestRetireLetsTheOldServerFinishWhileANewOneAnswers(t *testing.T) {
	stateDir := t.TempDir()
	idleTimeout := 600 * time.Millisecond
	entered := make(chan struct{})
	serve := func(name string) (*Server, chan error) {
		srv := &Server{StateDir: stateDir, IdleTimeout: idleTimeout, Handler: func(req Request) Response {
			if req.Event == "slow" {
				close(entered)
				time.Sleep(3 * idleTimeout)
			}
			return Response{Stdout: name}
		}}
		if _, err := srv.Start(); err != nil {
			t.Fatalf("Start failed: %v", err)
		}
		done := make(chan error, 1)
		go func() { done <- srv.Serve() }()
		return srv, done
	}
	oldServer, oldDone := serve("old")
	slow := make(chan Response, 1)
	go func() {
		resp, _ := Call(stateDir, Request{Event: "slow"}, 10*time.Second)
		slow <- resp
	}()
	<-entered
	retiredPath, err := Retire(stateDir)
	if err != nil {
		t.Fatalf("Retire failed: %v", err)
	}
	if path, err := Retire(stateDir); path != "" || err != nil {
		t.Fatalf("Retire without a server: path=%q err=%v", path, err)
	}
	go HoldRetiredServerOpen(retiredPath, idleTimeout/10)
	if resp := <-slow; resp.Stdout != "old" || len(oldDone) > 0 {
		t.Fatalf("the retired server closed during its running call: %+v", resp)
	}
	newServer, newDone := serve("new")
	oldServer.Stop()
	<-oldDone
	if resp, err := Call(stateDir, Request{}, time.Second); err != nil || resp.Stdout != "new" {
		t.Fatalf("the new server did not answer: resp=%+v err=%v", resp, err)
	}
	newServer.Stop()
	<-newDone
	if _, err := ReadEndpoint(stateDir); err == nil {
		t.Fatal("a closed server left its endpoint file behind")
	}
}

func TestStartLockIsFreeWhileTheFirstCallRuns(t *testing.T) {
	stateDir := t.TempDir()
	srv := &Server{StateDir: stateDir, Handler: func(Request) Response {
		if unlock, ok := acquireStartLock(stateDir); ok {
			unlock()
			return Response{Stdout: "free"}
		}
		return Response{Stdout: "held"}
	}}
	done := make(chan struct{})
	go func() {
		defer close(done)
		for {
			if _, err := os.Stat(startLockPath(stateDir)); err == nil {
				break
			}
			time.Sleep(time.Millisecond)
		}
		time.Sleep(50 * time.Millisecond)
		if _, err := srv.Start(); err == nil {
			_ = srv.Serve()
		}
	}()
	resp, err := EnsureAndCall(stateDir, "go", Request{}, 5*time.Second)
	if err != nil || resp.Stdout != "free" {
		t.Fatalf("the first call kept the start lock: resp=%+v err=%v", resp, err)
	}
	srv.Stop()
	<-done
}

func TestCleanupLeavesTheEndpointWhileAnotherServerStarts(t *testing.T) {
	stateDir := t.TempDir()
	srv := &Server{StateDir: stateDir}
	if _, err := srv.Start(); err != nil {
		t.Fatalf("Start failed: %v", err)
	}
	if _, ok := acquireStartLock(stateDir); !ok {
		t.Fatal("the start lock was taken")
	}
	srv.cleanup()
	if _, err := ReadEndpoint(stateDir); err != nil {
		t.Fatalf("cleanup removed an endpoint file while the start lock was held: %v", err)
	}
}

func TestServerIdleShutdown(t *testing.T) {
	stateDir := t.TempDir()
	srv := &Server{
		StateDir:    stateDir,
		IdleTimeout: 60 * time.Millisecond,
	}
	if _, err := srv.Start(); err != nil {
		t.Fatalf("Start failed: %v", err)
	}
	done := make(chan error, 1)
	go func() { done <- srv.Serve() }()
	select {
	case err := <-done:
		if err != nil {
			t.Fatalf("Serve returned error: %v", err)
		}
	case <-time.After(2 * time.Second):
		srv.Stop()
		t.Fatal("daemon did not shut down after idle timeout")
	}
}

func TestStopAndWaitSkipsWaitOnUnauthorizedResponse(t *testing.T) {
	stateDir := t.TempDir()
	srv := &Server{
		StateDir:    stateDir,
		UseTCP:      true,
		IdleTimeout: 5 * time.Second,
	}
	ep, err := srv.Start()
	if err != nil {
		t.Fatalf("Start failed: %v", err)
	}
	done := make(chan error, 1)
	go func() { done <- srv.Serve() }()
	defer func() {
		srv.Stop()
		<-done
	}()

	var sleeper *exec.Cmd
	if runtime.GOOS == "windows" {
		sleeper = exec.Command("cmd", "/c", "ping -n 10 127.0.0.1 >nul")
	} else {
		sleeper = exec.Command("sleep", "10")
	}
	if err := sleeper.Start(); err != nil {
		t.Fatalf("failed to start sleeper process: %v", err)
	}
	defer func() {
		_ = sleeper.Process.Kill()
		_ = sleeper.Wait()
	}()

	ep.Token = "wrong-token"
	ep.PID = sleeper.Process.Pid
	badEp, _ := json.Marshal(ep)
	if err := os.WriteFile(filepath.Join(stateDir, "endpoint.json"), badEp, 0o600); err != nil {
		t.Fatal(err)
	}

	start := time.Now()
	resp, err := StopAndWait(stateDir, 2*time.Second)
	elapsed := time.Since(start)
	if err != nil {
		t.Fatalf("expected nil error on unauthorized reply, got %v", err)
	}
	if resp.ExitCode != 1 || resp.Stderr != "unauthorized" {
		t.Fatalf("unexpected response: %+v", resp)
	}
	if elapsed >= time.Second {
		t.Fatalf("expected immediate return on non-zero stop reply, took %v", elapsed)
	}
}

func TestOpenProcessWatcherReportsTimeoutAndExit(t *testing.T) {
	var cmd *exec.Cmd
	if runtime.GOOS == "windows" {
		cmd = exec.Command("cmd", "/c", "ping -n 10 127.0.0.1 >nul")
	} else {
		cmd = exec.Command("sleep", "10")
	}
	if err := cmd.Start(); err != nil {
		t.Fatalf("failed to start helper process: %v", err)
	}
	waitFn, closeFn := openProcessWatcher(cmd.Process.Pid)
	if closeFn != nil {
		defer closeFn()
	}
	if err := waitFn(30 * time.Millisecond); err == nil {
		_ = cmd.Process.Kill()
		_ = cmd.Wait()
		t.Fatal("expected timeout error while process is still running")
	}
	_ = cmd.Process.Kill()
	_ = cmd.Wait()
	if err := waitFn(2 * time.Second); err != nil {
		t.Fatalf("expected nil error after process exited, got %v", err)
	}
}

func TestEnsureAndCallDoesNotRetryAfterRequestSent(t *testing.T) {
	stateDir := t.TempDir()
	var calls atomic.Int32
	srv := &Server{
		StateDir:    stateDir,
		UseTCP:      true,
		IdleTimeout: 5 * time.Second,
		Handler: func(req Request) Response {
			calls.Add(1)
			time.Sleep(150 * time.Millisecond)
			return Response{ExitCode: 0, Stdout: "late\n"}
		},
	}
	if _, err := srv.Start(); err != nil {
		t.Fatalf("Start failed: %v", err)
	}
	done := make(chan error, 1)
	go func() { done <- srv.Serve() }()
	defer func() {
		srv.Stop()
		<-done
	}()

	_, err := EnsureAndCall(stateDir, "/nonexistent/cde-hooks", Request{Runtime: "claude", Event: "PreToolUse"}, 40*time.Millisecond)
	if !WasRequestSent(err) {
		t.Fatalf("expected WasRequestSent error, got %v", err)
	}
	time.Sleep(200 * time.Millisecond)
	if got := calls.Load(); got != 1 {
		t.Fatalf("expected exactly 1 server execution, got %d", got)
	}
}

func TestAcquireStartLockExcludesConcurrentWaitersAndRecoversStale(t *testing.T) {
	stateDir := t.TempDir()
	release, ok := acquireStartLock(stateDir)
	if !ok {
		t.Fatal("expected first lock acquisition to succeed")
	}
	var contenders atomic.Int32
	var wg sync.WaitGroup
	for i := 0; i < 8; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			if unlock, got := acquireStartLock(stateDir); got {
				contenders.Add(1)
				unlock()
			}
		}()
	}
	wg.Wait()
	if got := contenders.Load(); got != 0 {
		t.Fatalf("expected 0 concurrent acquisitions while held, got %d", got)
	}
	release()

	lockPath := startLockPath(stateDir)
	if err := os.WriteFile(lockPath, []byte("999999\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	old := time.Now().Add(-startLockStaleAfter - time.Second)
	if err := os.Chtimes(lockPath, old, old); err != nil {
		t.Fatal(err)
	}
	release2, ok2 := acquireStartLock(stateDir)
	if !ok2 {
		t.Fatal("expected stale lock to be recovered")
	}
	release2()
	if _, err := os.Stat(lockPath); !errors.Is(err, os.ErrNotExist) {
		t.Fatalf("expected lock file removed on release, got %v", err)
	}
}
