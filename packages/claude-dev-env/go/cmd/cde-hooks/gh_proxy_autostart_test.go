package main

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"testing"
	"time"

	"cdehooks/internal/daemon"
)

func TestServeAutoStartsGHProxyOnlyWhenTokenExists(t *testing.T) {
	var seenAuth string
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		seenAuth = r.Header.Get("Authorization")
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"rate":{"limit":5000}}`))
	}))
	defer upstream.Close()

	stateWithTok := t.TempDir()
	tokFile := filepath.Join(t.TempDir(), "gh-token")
	if err := os.WriteFile(tokFile, []byte("ghs_auto_secret\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	t.Setenv("CDE_GH_TOKEN_FILE", tokFile)
	t.Setenv("CDE_GH_VAULT_FILE", filepath.Join(t.TempDir(), "missing"))

	done := make(chan int, 1)
	go func() {
		var out, errBuf bytes.Buffer
		done <- run([]string{"serve", "--state-dir", stateWithTok, "--tcp", "--gh-upstream", upstream.URL}, bytes.NewReader(nil), &out, &errBuf)
	}()

	var ep daemon.Endpoint
	deadline := time.Now().Add(5 * time.Second)
	for time.Now().Before(deadline) {
		if read, err := daemon.ReadEndpoint(stateWithTok); err == nil {
			ep = read
			break
		}
		time.Sleep(20 * time.Millisecond)
	}
	if ep.Address == "" || ep.GHProxyAddr == "" {
		t.Fatalf("expected endpoint with gh_proxy_addr, got %+v", ep)
	}

	resp, err := http.Get("http://" + ep.GHProxyAddr + "/rate_limit")
	if err != nil {
		t.Fatalf("GET via auto-started proxy failed: %v", err)
	}
	_ = resp.Body.Close()
	if resp.StatusCode != http.StatusOK || seenAuth != "Bearer ghs_auto_secret" {
		t.Fatalf("expected 200 with injected Bearer token, got status=%d auth=%q", resp.StatusCode, seenAuth)
	}

	req, _ := http.NewRequest(http.MethodPut, "http://"+ep.GHProxyAddr+"/repos/org/repo/pulls/7/merge", bytes.NewBufferString(`{}`))
	mergeResp, err := http.DefaultClient.Do(req)
	if err != nil {
		t.Fatalf("PUT merge via proxy failed: %v", err)
	}
	_ = mergeResp.Body.Close()
	if mergeResp.StatusCode != http.StatusForbidden {
		t.Fatalf("expected 403 Forbidden for merge write, got %d", mergeResp.StatusCode)
	}

	_, _ = daemon.StopAndWait(stateWithTok, 5*time.Second)
	select {
	case code := <-done:
		if code != 0 {
			t.Fatalf("serve exited %d", code)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("serve did not exit")
	}

	stateNoTok := t.TempDir()
	t.Setenv("CDE_GH_TOKEN_FILE", filepath.Join(t.TempDir(), "missing"))
	t.Setenv("HOME", t.TempDir())
	t.Setenv("USERPROFILE", t.TempDir())
	doneNoTok := make(chan int, 1)
	go func() {
		var out, errBuf bytes.Buffer
		doneNoTok <- run([]string{"serve", "--state-dir", stateNoTok, "--tcp", "--gh-upstream", upstream.URL}, bytes.NewReader(nil), &out, &errBuf)
	}()

	var epNoTok daemon.Endpoint
	deadline = time.Now().Add(5 * time.Second)
	for time.Now().Before(deadline) {
		if read, err := daemon.ReadEndpoint(stateNoTok); err == nil {
			epNoTok = read
			break
		}
		time.Sleep(20 * time.Millisecond)
	}
	if epNoTok.Address == "" {
		t.Fatal("expected daemon endpoint without token")
	}
	if epNoTok.GHProxyAddr != "" {
		t.Fatalf("expected empty gh_proxy_addr when no token exists, got %q", epNoTok.GHProxyAddr)
	}
	raw, _ := os.ReadFile(filepath.Join(stateNoTok, "endpoint.json"))
	var parsed map[string]any
	_ = json.Unmarshal(raw, &parsed)
	if _, exists := parsed["gh_proxy_addr"]; exists {
		t.Fatalf("expected gh_proxy_addr omitted from endpoint.json, got %s", string(raw))
	}

	_, _ = daemon.StopAndWait(stateNoTok, 5*time.Second)
	select {
	case code := <-doneNoTok:
		if code != 0 {
			t.Fatalf("no-token serve exited %d", code)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("no-token serve did not exit")
	}
}
