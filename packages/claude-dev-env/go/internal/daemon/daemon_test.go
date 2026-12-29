package daemon

import (
	"encoding/json"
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
