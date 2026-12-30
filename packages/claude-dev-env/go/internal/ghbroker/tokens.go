package ghbroker

import (
	"errors"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"sync"
	"time"
)

type TokenSource interface {
	Token() (string, error)
}

type FileTokenSource struct {
	Paths []string

	mu       sync.Mutex
	cached   string
	pathUsed string
	modTime  time.Time
}

func DefaultTokenSource() *FileTokenSource {
	var paths []string
	if env := strings.TrimSpace(os.Getenv("CDE_GH_TOKEN_FILE")); env != "" {
		paths = append(paths, env)
	}
	paths = append(paths, "/opt/antigravity/tokens/github/access_token")
	if env := strings.TrimSpace(os.Getenv("CDE_GH_VAULT_FILE")); env != "" {
		paths = append(paths, env)
	}
	if home, err := os.UserHomeDir(); err == nil && home != "" {
		paths = append(paths, filepath.Join(home, ".config", "cde-hooks", "github-token"))
	}
	return &FileTokenSource{Paths: paths}
}

func (f *FileTokenSource) Token() (string, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	for _, p := range f.Paths {
		info, err := os.Stat(p)
		if err != nil || info.IsDir() {
			continue
		}
		if p == f.pathUsed && info.ModTime().Equal(f.modTime) && f.cached != "" {
			return f.cached, nil
		}
		raw, err := os.ReadFile(p)
		if err != nil {
			continue
		}
		tok := strings.TrimSpace(string(raw))
		if tok != "" {
			f.cached = tok
			f.pathUsed = p
			f.modTime = info.ModTime()
			return tok, nil
		}
	}
	return "", errors.New("no github token available in local vault or cloud token store")
}

type StaticTokenSource string

func (s StaticTokenSource) Token() (string, error) {
	if strings.TrimSpace(string(s)) == "" {
		return "", errors.New("empty token")
	}
	return strings.TrimSpace(string(s)), nil
}

func SanitizedEnv(environ []string, proxyAddr string, proxyToken string) []string {
	if strings.TrimSpace(proxyAddr) == "" {
		return slices.Clone(environ)
	}
	blocked := map[string]bool{
		"GH_TOKEN":                true,
		"GITHUB_TOKEN":            true,
		"GITHUB_ENTERPRISE_TOKEN": true,
		"GH_ENTERPRISE_TOKEN":     true,
		"CDE_GH_PROXY_URL":        true,
		"CDE_GH_PROXY_TOKEN":      true,
	}
	out := make([]string, 0, len(environ)+2)
	for _, kv := range environ {
		eq := strings.IndexByte(kv, '=')
		if eq <= 0 {
			continue
		}
		key := strings.ToUpper(kv[:eq])
		if blocked[key] {
			continue
		}
		out = append(out, kv)
	}
	addr := strings.TrimPrefix(strings.TrimPrefix(strings.TrimSpace(proxyAddr), "http://"), "https://")
	out = append(out, "CDE_GH_PROXY_URL=http://"+addr)
	if tok := strings.TrimSpace(proxyToken); tok != "" {
		out = append(out, "CDE_GH_PROXY_TOKEN="+tok)
	}
	return out
}
