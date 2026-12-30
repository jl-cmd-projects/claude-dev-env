package ghbroker

import (
	"bytes"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestProxyBlocksAllMergeAndForceRefShapes(t *testing.T) {
	upstreamHit := false
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		upstreamHit = true
		if r.Header.Get("Authorization") != "Bearer secret-daemon-token" {
			t.Errorf("expected injected daemon token, got %q", r.Header.Get("Authorization"))
		}
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte(`{"ok":true}`))
	}))
	defer upstream.Close()

	proxy, err := NewProxy(upstream.URL, StaticTokenSource("secret-daemon-token"), nil)
	if err != nil {
		t.Fatalf("NewProxy failed: %v", err)
	}
	srv := httptest.NewServer(proxy)
	defer srv.Close()

	blockedCases := []struct {
		name   string
		method string
		path   string
		body   string
	}{
		{"rest_pr_merge", "PUT", "/repos/org/repo/pulls/42/merge", `{"merge_method":"squash"}`},
		{"rest_pr_merge_dotdot", "PUT", "/repos/org/repo/issues/../pulls/42/merge", `{}`},
		{"rest_branch_merge", "POST", "/repos/org/repo/merges", `{"base":"main","head":"feat"}`},
		{"graphql_merge_pr", "POST", "/graphql", `{"query":"mutation { mergePullRequest(input:{pullRequestId:\"1\"}) { clientMutationId } }"}`},
		{"graphql_auto_merge", "POST", "/graphql", `{"query":"mutation { enablePullRequestAutoMerge(input:{pullRequestId:\"1\"}) { clientMutationId } }"}`},
		{"graphql_enqueue_pr", "POST", "/graphql", `{"query":"mutation { enqueuePullRequest(input:{pullRequestId:\"1\"}) { clientMutationId } }"}`},
		{"graphql_merge_branch", "POST", "/graphql", `{"query":"mutation { mergeBranch(input:{repositoryId:\"1\",base:\"main\",head:\"feat\"}) { clientMutationId } }"}`},
		{"graphql_raw_enqueue", "POST", "/graphql", `mutation { enqueuePullRequest(input:{pullRequestId:"1"}) { clientMutationId } }`},
		{"graphql_dup_case_keys", "POST", "/graphql", `{"query":"mutation { enqueuePullRequest(input:{pullRequestId:\"1\"}) { clientMutationId } }","QUERY":"{ viewer { login } }"}`},
		{"graphql_dup_unicode_key", "POST", "/graphql", `{"query":"mutation { mergePullRequest(input:{pullRequestId:\"1\"}) { clientMutationId } }","\u0071uery":"{ viewer { login } }"}`},
		{"rest_force_ref", "PATCH", "/repos/org/repo/git/refs/heads/main", `{"sha":"abc","force":true}`},
		{"rest_force_ref_dup_keys", "PATCH", "/repos/org/repo/git/refs/heads/main", `{"sha":"abc","force":true,"FORCE":false}`},
		{"rest_delete_main", "DELETE", "/repos/org/repo/git/refs/heads/main", ``},
	}

	for _, tc := range blockedCases {
		t.Run(tc.name, func(t *testing.T) {
			upstreamHit = false
			req, _ := http.NewRequest(tc.method, srv.URL+tc.path, strings.NewReader(tc.body))
			req.Header.Set("Authorization", "Bearer attacker-fake-token")
			resp, err := http.DefaultClient.Do(req)
			if err != nil {
				t.Fatalf("request failed: %v", err)
			}
			_ = resp.Body.Close()
			if resp.StatusCode != http.StatusForbidden {
				t.Fatalf("expected 403 Forbidden for %s, got %d", tc.name, resp.StatusCode)
			}
			if upstreamHit {
				t.Fatalf("upstream should not have been called for blocked case %s", tc.name)
			}
		})
	}

	readCases := []struct {
		name   string
		method string
		path   string
		body   string
	}{
		{"rest_get_pr", "GET", "/repos/org/repo/pulls/42", ``},
		{"graphql_query", "POST", "/graphql", `{"query":"query { viewer { login } }"}`},
	}
	for _, tc := range readCases {
		t.Run(tc.name, func(t *testing.T) {
			upstreamHit = false
			req, _ := http.NewRequest(tc.method, srv.URL+tc.path, bytes.NewBufferString(tc.body))
			resp, err := http.DefaultClient.Do(req)
			if err != nil {
				t.Fatalf("request failed: %v", err)
			}
			_ = resp.Body.Close()
			if resp.StatusCode != http.StatusOK || !upstreamHit {
				t.Fatalf("expected 200 and upstream hit for %s, got status=%d hit=%v", tc.name, resp.StatusCode, upstreamHit)
			}
		})
	}
}

func TestFileTokenSourceAndSanitizedEnv(t *testing.T) {
	dir := t.TempDir()
	tokPath := filepath.Join(dir, "access_token")
	if err := os.WriteFile(tokPath, []byte("ghs_cloud_token\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	src := &FileTokenSource{Paths: []string{filepath.Join(dir, "missing"), tokPath}}
	tok, err := src.Token()
	if err != nil || tok != "ghs_cloud_token" {
		t.Fatalf("unexpected token=%q err=%v", tok, err)
	}

	env := SanitizedEnv([]string{
		"PATH=/usr/bin",
		"GH_TOKEN=secret1",
		"GITHUB_TOKEN=secret2",
		"CDE_GH_PROXY_URL=http://stale:1234",
		"CDE_GH_PROXY_TOKEN=stale-token",
		"HOME=/home/user",
	}, "127.0.0.1:45678", "fresh-token")
	proxyVals := 0
	tokenVals := 0
	for _, kv := range env {
		if strings.HasPrefix(kv, "GH_TOKEN=") || strings.HasPrefix(kv, "GITHUB_TOKEN=") {
			t.Fatalf("raw token leaked into env: %s", kv)
		}
		if kv == "CDE_GH_PROXY_URL=http://stale:1234" {
			t.Fatalf("stale proxy URL was not replaced: %s", kv)
		}
		if kv == "CDE_GH_PROXY_TOKEN=stale-token" {
			t.Fatalf("stale proxy token was not replaced: %s", kv)
		}
		if kv == "CDE_GH_PROXY_URL=http://127.0.0.1:45678" {
			proxyVals++
		}
		if kv == "CDE_GH_PROXY_TOKEN=fresh-token" {
			tokenVals++
		}
	}
	if proxyVals != 1 || tokenVals != 1 {
		t.Fatalf("expected one proxy URL and one token, got url=%d token=%d in %v", proxyVals, tokenVals, env)
	}

	raw := []string{"PATH=/usr/bin", "GH_TOKEN=keepme"}
	untouched := SanitizedEnv(raw, "", "")
	if len(untouched) != 2 || untouched[1] != "GH_TOKEN=keepme" {
		t.Fatalf("empty proxyAddr must leave env untouched, got %v", untouched)
	}
}

func TestProxyEnforcesTokenAndLoopbackHost(t *testing.T) {
	var seenProxyToken string
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		seenProxyToken = r.Header.Get("X-CDE-Proxy-Token")
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte(`{"ok":true}`))
	}))
	defer upstream.Close()

	proxy, err := NewProxy(upstream.URL, StaticTokenSource("secret-daemon-token"), nil)
	if err != nil {
		t.Fatal(err)
	}
	proxy.AuthToken = "local-auth-token"
	srv := httptest.NewServer(proxy)
	defer srv.Close()

	missingResp, err := http.Get(srv.URL + "/rate_limit")
	if err != nil {
		t.Fatal(err)
	}
	_ = missingResp.Body.Close()
	if missingResp.StatusCode != http.StatusUnauthorized {
		t.Fatalf("expected 401 without proxy token, got %d", missingResp.StatusCode)
	}

	badHostReq, _ := http.NewRequest(http.MethodGet, srv.URL+"/rate_limit", nil)
	badHostReq.Host = "evil.example:80"
	badHostReq.Header.Set("X-CDE-Proxy-Token", "local-auth-token")
	badHostResp, err := http.DefaultClient.Do(badHostReq)
	if err != nil {
		t.Fatal(err)
	}
	_ = badHostResp.Body.Close()
	if badHostResp.StatusCode != http.StatusForbidden {
		t.Fatalf("expected 403 for non-loopback Host header, got %d", badHostResp.StatusCode)
	}

	goodReq, _ := http.NewRequest(http.MethodGet, srv.URL+"/rate_limit", nil)
	goodReq.Header.Set("X-CDE-Proxy-Token", "local-auth-token")
	goodResp, err := http.DefaultClient.Do(goodReq)
	if err != nil {
		t.Fatal(err)
	}
	_ = goodResp.Body.Close()
	if goodResp.StatusCode != http.StatusOK {
		t.Fatalf("expected 200 with valid token, got %d", goodResp.StatusCode)
	}
	if seenProxyToken != "" {
		t.Fatalf("expected X-CDE-Proxy-Token stripped upstream, got %q", seenProxyToken)
	}

	for _, badAddr := range []string{":8080", "0.0.0.0:8080", "[::]:8080", "example.com:8080"} {
		if IsLoopbackBindAddr(badAddr) {
			t.Fatalf("expected %q rejected as non-loopback bind addr", badAddr)
		}
	}
	for _, okAddr := range []string{"127.0.0.1:0", "127.0.0.1:8080", "[::1]:8080", "localhost:8080"} {
		if !IsLoopbackBindAddr(okAddr) {
			t.Fatalf("expected %q accepted as loopback bind addr", okAddr)
		}
	}
}
