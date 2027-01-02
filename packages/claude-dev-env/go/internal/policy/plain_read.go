package policy

import (
	"regexp"
	"slices"
	"strings"
)

var (
	rePullRequestWord  = regexp.MustCompile(`\b(?:gh|push|pull_request)\b`)
	reHarmlessRedirect = regexp.MustCompile(`\d?>&\d\b|&?\d?>{1,2}\s*/dev/null(?:[\s;|&)]|$)`)
	allPrintPrograms   = strings.Fields("ls cat head tail wc grep rg pwd echo stat du df which cut tr jq diff cd true")
	allGitReads        = strings.Fields("status log diff show grep rev-parse ls-files blame")
)

func IsPlainRead(command string) bool {
	if rePullRequestWord.MatchString(command) || strings.Contains(command, "<<") ||
		strings.Contains(reHarmlessRedirect.ReplaceAllString(command, " "), ">") {
		return false
	}
	segments, exceeded := ParseSegmentsChecked(command)
	for _, seg := range segments {
		isGitRead := seg.Program == "git" && len(seg.Args) > 0 && slices.Contains(allGitReads, seg.Args[0])
		if !isGitRead && !slices.Contains(allPrintPrograms, seg.Program) {
			return false
		}
	}
	return !exceeded && len(segments) > 0
}
