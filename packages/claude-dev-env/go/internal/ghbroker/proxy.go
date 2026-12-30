package ghbroker

import (
	"bytes"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httputil"
	"net/url"
	"path"
	"regexp"
	"strings"
)

type WriteAction string

const (
	ActionRead               WriteAction = "read"
	ActionMergePR            WriteAction = "merge_pr"
	ActionAutoMergePR        WriteAction = "auto_merge_pr"
	ActionEnqueuePR          WriteAction = "enqueue_pr"
	ActionMergeBranch        WriteAction = "merge_branch"
	ActionForcePushRef       WriteAction = "force_push_ref"
	ActionDeleteProtectedRef WriteAction = "delete_protected_ref"
	ActionCreatePR           WriteAction = "create_pr"
	ActionResolveThread      WriteAction = "resolve_thread"
	ActionCloseIssue         WriteAction = "close_issue"
	ActionWorkflowDispatch   WriteAction = "workflow_dispatch"
	ActionOtherWrite         WriteAction = "other_write"
)

type WriteDecision struct {
	Allowed bool
	Action  WriteAction
	Reason  string
}

type PolicyFunc func(action WriteAction, method string, cleanPath string, body []byte) WriteDecision

var (
	reMergePR          = regexp.MustCompile(`^/repos/[^/]+/[^/]+/pulls/[0-9]+/merge$`)
	reMergeBranch      = regexp.MustCompile(`^/repos/[^/]+/[^/]+/merges$`)
	reCreatePR         = regexp.MustCompile(`^/repos/[^/]+/[^/]+/pulls$`)
	reUpdateRef        = regexp.MustCompile(`^/repos/[^/]+/[^/]+/git/refs/.+$`)
	reDeleteProtected  = regexp.MustCompile(`^/repos/[^/]+/[^/]+/git/refs/heads/(main|master)$`)
	reIssueUpdate      = regexp.MustCompile(`^/repos/[^/]+/[^/]+/issues/[0-9]+$`)
	reWorkflowDispatch = regexp.MustCompile(`^/repos/[^/]+/[^/]+/actions/workflows/[^/]+/dispatches$`)
	reGraphQLMutation  = regexp.MustCompile(`(?i)\bmutation\b`)
)

func ClassifyRequest(method string, rawPath string, body []byte) WriteAction {
	upperMethod := strings.ToUpper(strings.TrimSpace(method))
	cleanPath := path.Clean("/" + rawPath)
	if upperMethod == http.MethodGet || upperMethod == http.MethodHead || upperMethod == http.MethodOptions {
		return ActionRead
	}
	if cleanPath == "/graphql" && upperMethod == http.MethodPost {
		return classifyGraphQL(body)
	}
	switch {
	case upperMethod == http.MethodPut && reMergePR.MatchString(cleanPath):
		return ActionMergePR
	case upperMethod == http.MethodPost && reMergeBranch.MatchString(cleanPath):
		return ActionMergeBranch
	case upperMethod == http.MethodPost && reCreatePR.MatchString(cleanPath):
		return ActionCreatePR
	case upperMethod == http.MethodPatch && reUpdateRef.MatchString(cleanPath):
		var payload map[string]any
		if json.Unmarshal(body, &payload) == nil {
			if force, ok := payload["force"].(bool); ok && force {
				return ActionForcePushRef
			}
		}
		return ActionOtherWrite
	case upperMethod == http.MethodDelete && reDeleteProtected.MatchString(cleanPath):
		return ActionDeleteProtectedRef
	case upperMethod == http.MethodPatch && reIssueUpdate.MatchString(cleanPath):
		var payload map[string]any
		if json.Unmarshal(body, &payload) == nil {
			if st, ok := payload["state"].(string); ok && strings.EqualFold(st, "closed") {
				return ActionCloseIssue
			}
		}
		return ActionOtherWrite
	case upperMethod == http.MethodPost && reWorkflowDispatch.MatchString(cleanPath):
		return ActionWorkflowDispatch
	default:
		return ActionOtherWrite
	}
}

func classifyGraphQL(body []byte) WriteAction {
	var payload struct {
		Query string `json:"query"`
	}
	q := ""
	if err := json.Unmarshal(body, &payload); err != nil {
		q = string(body)
		if !reGraphQLMutation.MatchString(q) {
			return ActionOtherWrite
		}
	} else {
		q = payload.Query
		if !reGraphQLMutation.MatchString(q) {
			return ActionRead
		}
	}
	lower := strings.ToLower(q)
	switch {
	case strings.Contains(lower, "mergepullrequest"):
		return ActionMergePR
	case strings.Contains(lower, "enablepullrequestautomerge"):
		return ActionAutoMergePR
	case strings.Contains(lower, "enqueuepullrequest"):
		return ActionEnqueuePR
	case strings.Contains(lower, "mergebranch"):
		return ActionMergeBranch
	case strings.Contains(lower, "resolvereviewthread"):
		return ActionResolveThread
	case strings.Contains(lower, "createpullrequest"):
		return ActionCreatePR
	case strings.Contains(lower, "closeissue"):
		return ActionCloseIssue
	default:
		return ActionOtherWrite
	}
}

func DefaultPolicy(action WriteAction, method string, cleanPath string, body []byte) WriteDecision {
	switch action {
	case ActionRead:
		return WriteDecision{Allowed: true, Action: action}
	case ActionMergePR, ActionAutoMergePR, ActionEnqueuePR, ActionMergeBranch:
		return WriteDecision{
			Allowed: false,
			Action:  action,
			Reason:  "Blocked GitHub merge write: merge review approval required",
		}
	case ActionForcePushRef, ActionDeleteProtectedRef:
		return WriteDecision{
			Allowed: false,
			Action:  action,
			Reason:  "Blocked destructive GitHub ref write: " + string(action),
		}
	default:
		return WriteDecision{Allowed: true, Action: action}
	}
}

type Proxy struct {
	Upstream *url.URL
	Tokens   TokenSource
	Policy   PolicyFunc
	rp       *httputil.ReverseProxy
}

func NewProxy(upstreamURL string, tokens TokenSource, policy PolicyFunc) (*Proxy, error) {
	if upstreamURL == "" {
		upstreamURL = "https://api.github.com"
	}
	parsed, err := url.Parse(upstreamURL)
	if err != nil {
		return nil, err
	}
	if policy == nil {
		policy = DefaultPolicy
	}
	p := &Proxy{
		Upstream: parsed,
		Tokens:   tokens,
		Policy:   policy,
	}
	p.rp = httputil.NewSingleHostReverseProxy(parsed)
	origDirector := p.rp.Director
	p.rp.Director = func(req *http.Request) {
		origDirector(req)
		req.Host = parsed.Host
	}
	return p, nil
}

func (p *Proxy) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	var body []byte
	if r.Body != nil {
		var err error
		body, err = io.ReadAll(io.LimitReader(r.Body, 4<<20))
		if err != nil {
			writeJSONError(w, http.StatusBadRequest, "failed to read request body")
			return
		}
		r.Body = io.NopCloser(bytes.NewReader(body))
	}
	cleanPath := path.Clean("/" + r.URL.Path)
	action := ClassifyRequest(r.Method, cleanPath, body)
	decision := p.Policy(action, r.Method, cleanPath, body)
	if !decision.Allowed {
		writeJSONError(w, http.StatusForbidden, decision.Reason)
		return
	}
	r.Header.Del("Authorization")
	if p.Tokens != nil {
		tok, err := p.Tokens.Token()
		if err != nil {
			writeJSONError(w, http.StatusBadGateway, err.Error())
			return
		}
		r.Header.Set("Authorization", "Bearer "+tok)
	}
	p.rp.ServeHTTP(w, r)
}

func writeJSONError(w http.ResponseWriter, status int, message string) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(map[string]string{
		"message": message,
		"source":  "cde-hooks-ghbroker",
	})
}
