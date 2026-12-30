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
	"cdehooks/internal/ghbroker"
)

func TestServeAutoStartsGHProxyOnlyWhenTokenExists(t *testing.T) {
	var seenAuth string
	var seenProxyToken string
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		seenAuth = r.Header.Get("Authorization")
		seenProxyToken = r.Header.Get("X-CDE-Proxy-Token")
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"rate":{"limit":5000}}`))
	}))
	defer upstream.Close()

	stateWithTok := t.TempDir()
	tokFile := filepath.Join(t.TempDir(), "gh-token")
	if err := os.WriteFile(tokFile, []byte("ghs_auto_secret\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	tokSrc := &ghbroker.FileTokenSource{Paths: []string{tokFile}}

	done := make(chan int, 1)
	go func() {
		var errBuf bytes.Buffer
		done <- runServeWithTokenSource([]string{"--state-dir", stateWithTok, "--tcp", "--gh-upstream", upstream.URL}, tokSrc, &errBuf)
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
	if ep.Address == "" || ep.GHProxyAddr == "" || ep.GHProxyToken == "" {
		t.Fatalf("expected endpoint with gh_proxy_addr and gh_proxy_token, got %+v", ep)
	}

	unauthResp, err := http.Get("http://" + ep.GHProxyAddr + "/rate_limit")
	if err != nil {
		t.Fatalf("unauthenticated GET failed: %v", err)
	}
	_ = unauthResp.Body.Close()
	if unauthResp.StatusCode != http.StatusUnauthorized {
		t.Fatalf("expected 401 without proxy token, got %d", unauthResp.StatusCode)
	}

	getReq, _ := http.NewRequest(http.MethodGet, "http://"+ep.GHProxyAddr+"/rate_limit", nil)
	getReq.Header.Set("X-CDE-Proxy-Token", ep.GHProxyToken)
	resp, err := http.DefaultClient.Do(getReq)
	if err != nil {
		t.Fatalf("GET via auto-started proxy failed: %v", err)
	}
	_ = resp.Body.Close()
	if resp.StatusCode != http.StatusOK || seenAuth != "Bearer ghs_auto_secret" || seenProxyToken != "" {
		t.Fatalf("expected 200 with injected Bearer token and stripped proxy token, got status=%d auth=%q proxyTok=%q", resp.StatusCode, seenAuth, seenProxyToken)
	}

	req, _ := http.NewRequest(http.MethodPut, "http://"+ep.GHProxyAddr+"/repos/org/repo/pulls/7/merge", bytes.NewBufferString(`{}`))
	req.Header.Set("X-CDE-Proxy-Token", ep.GHProxyToken)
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
	emptyTokSrc := &ghbroker.FileTokenSource{Paths: []string{filepath.Join(t.TempDir(), "missing")}}
	doneNoTok := make(chan int, 1)
	go func() {
		var errBuf bytes.Buffer
		doneNoTok <- runServeWithTokenSource([]string{"--state-dir", stateNoTok, "--tcp", "--gh-upstream", upstream.URL}, emptyTokSrc, &errBuf)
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
	if epNoTok.GHProxyAddr != "" || epNoTok.GHProxyToken != "" {
		t.Fatalf("expected empty gh_proxy fields when no token exists, got addr=%q tok=%q", epNoTok.GHProxyAddr, epNoTok.GHProxyToken)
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

	var badBindErr bytes.Buffer
	if code := runServeWithTokenSource([]string{"--state-dir", t.TempDir(), "--gh-proxy-addr", "0.0.0.0:0"}, tokSrc, &badBindErr); code != 1 {
		t.Fatalf("expected non-loopback bind rejected with exit 1, got %d (%s)", code, badBindErr.String())
	}
}
