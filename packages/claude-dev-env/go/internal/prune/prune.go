package prune

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"strings"
)

var permissionPathPattern = regexp.MustCompile(`^[A-Za-z]+\((.+)\)$`)

var concreteWorktreeMarkers = []string{
	"/.claude/worktrees/",
	"/.codex/worktrees/",
	"/.grok/worktrees/",
}

type PruneReport struct {
	AllowRemoved                 int      `json:"allow_removed"`
	DenyRemoved                  int      `json:"deny_removed"`
	AdditionalDirectoriesRemoved int      `json:"additional_directories_removed"`
	RemovedEntries               []string `json:"removed_entries"`
}

func IsExpiredWorktreeRule(rule string) bool {
	candidate := strings.TrimSpace(rule)
	if candidate == "" {
		return false
	}
	if m := permissionPathPattern.FindStringSubmatch(candidate); len(m) == 2 {
		candidate = m[1]
	}
	normalized := strings.ReplaceAll(candidate, "\\", "/")
	if strings.HasPrefix(normalized, "**/") {
		return false
	}
	lower := strings.ToLower(normalized)
	matchedMarker := ""
	markerIdx := -1
	for _, marker := range concreteWorktreeMarkers {
		if idx := strings.Index(lower, marker); idx >= 0 {
			matchedMarker = marker
			markerIdx = idx
			break
		}
	}
	if markerIdx < 0 {
		return false
	}
	if strings.Contains(normalized[:markerIdx], "*") {
		return false
	}
	tail := normalized[markerIdx+len(matchedMarker):]
	trimmedTail := strings.TrimSuffix(tail, "/**")
	trimmedTail = strings.TrimSuffix(trimmedTail, "/*")
	trimmedTail = strings.TrimSuffix(trimmedTail, "/")
	if trimmedTail == "" || strings.Contains(trimmedTail, "*") {
		return false
	}
	targetDir := normalized[:markerIdx+len(matchedMarker)] + trimmedTail
	if strings.Contains(targetDir, "/.claude/") && !strings.Contains(matchedMarker, "/.claude/") {
		return false
	}
	if claudeIdx := strings.Index(strings.ToLower(trimmedTail), "/.claude/"); claudeIdx > 0 {
		targetDir = normalized[:markerIdx+len(matchedMarker)] + trimmedTail[:claudeIdx]
	}
	fsPath := filepath.FromSlash(targetDir)
	_, err := os.Stat(fsPath)
	return os.IsNotExist(err)
}

func isRedundantClaudeWorktreeAllow(rule string, hasWildcardClaudeWorktree bool) bool {
	if !hasWildcardClaudeWorktree {
		return false
	}
	trimmed := strings.TrimSpace(rule)
	if !strings.HasPrefix(trimmed, "Edit(") || !strings.HasSuffix(trimmed, ")") {
		return false
	}
	inner := strings.ReplaceAll(trimmed[5:len(trimmed)-1], "\\", "/")
	if strings.HasPrefix(inner, "**/") {
		return false
	}
	return strings.Contains(strings.ToLower(inner), "/.claude/worktrees/")
}

func PrunePermissionsMap(settings map[string]any) PruneReport {
	report := PruneReport{RemovedEntries: []string{}}
	rawPerms, ok := settings["permissions"].(map[string]any)
	if !ok {
		return report
	}
	hasWildcardClaudeWorktree := false
	if rawAllow, exists := rawPerms["allow"].([]any); exists {
		for _, item := range rawAllow {
			if s, isStr := item.(string); isStr && s == "Edit(**/.claude/worktrees/**)" {
				hasWildcardClaudeWorktree = 1 == 1
				break
			}
		}
	}
	filterSlice := func(key string) int {
		rawList, exists := rawPerms[key].([]any)
		if !exists {
			return 0
		}
		kept := make([]any, 0, len(rawList))
		removed := 0
		for _, item := range rawList {
			text, isStr := item.(string)
			if isStr && (IsExpiredWorktreeRule(text) || (key == "allow" && isRedundantClaudeWorktreeAllow(text, hasWildcardClaudeWorktree))) {
				removed++
				report.RemovedEntries = append(report.RemovedEntries, key+": "+text)
				continue
			}
			kept = append(kept, item)
		}
		rawPerms[key] = kept
		return removed
	}
	report.AllowRemoved = filterSlice("allow")
	report.DenyRemoved = filterSlice("deny")
	report.AdditionalDirectoriesRemoved = filterSlice("additionalDirectories")
	return report
}

func PruneFile(path string, dryRun bool) (PruneReport, error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return PruneReport{}, err
	}
	var settings map[string]any
	if err := json.Unmarshal(raw, &settings); err != nil {
		return PruneReport{}, err
	}
	report := PrunePermissionsMap(settings)
	total := report.AllowRemoved + report.DenyRemoved + report.AdditionalDirectoriesRemoved
	if dryRun || total == 0 {
		return report, nil
	}
	encoded, err := json.MarshalIndent(settings, "", "  ")
	if err != nil {
		return report, err
	}
	encoded = append(encoded, '\n')
	tmpPath := path + ".tmp"
	if err := os.WriteFile(tmpPath, encoded, 0o600); err != nil {
		return report, err
	}
	if err := os.Rename(tmpPath, path); err != nil {
		_ = os.Remove(tmpPath)
		return report, err
	}
	return report, nil
}
