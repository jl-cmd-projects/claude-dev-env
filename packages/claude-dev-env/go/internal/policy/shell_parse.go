package policy

import (
	"path/filepath"
	"strings"
)

type Segment struct {
	Program string
	Args    []string
}

func ParseSegments(command string) []Segment {
	return parseSegmentsDepth(command, 0)
}

func parseSegmentsDepth(command string, depth int) []Segment {
	if depth > 4 || strings.TrimSpace(command) == "" {
		return nil
	}
	rawGroups := splitCommandGroups(command)
	var out []Segment
	for _, group := range rawGroups {
		tokens := tokenizeGroup(group)
		if len(tokens) == 0 {
			continue
		}
		seg, nested := unwrapSegment(tokens)
		if seg.Program != "" {
			out = append(out, seg)
		}
		for _, sub := range nested {
			out = append(out, parseSegmentsDepth(sub, depth+1)...)
		}
	}
	return out
}

func splitCommandGroups(command string) []string {
	var groups []string
	var cur strings.Builder
	inSingle := false
	inDouble := false
	escaped := false

	flush := func() {
		s := strings.TrimSpace(cur.String())
		if s != "" {
			groups = append(groups, s)
		}
		cur.Reset()
	}

	for i := 0; i < len(command); i++ {
		ch := command[i]
		if escaped {
			cur.WriteByte(ch)
			escaped = false
			continue
		}
		if !inSingle && ch == '\\' {
			cur.WriteByte(ch)
			escaped = true
			continue
		}
		if !inDouble && ch == '\'' {
			inSingle = !inSingle
			cur.WriteByte(ch)
			continue
		}
		if !inSingle && ch == '"' {
			inDouble = !inDouble
			cur.WriteByte(ch)
			continue
		}
		if !inSingle && !inDouble {
			if ch == '#' && (cur.Len() == 0 || command[i-1] == ' ' || command[i-1] == '\t') {
				for i < len(command) && command[i] != '\n' {
					i++
				}
				flush()
				continue
			}
			if ch == ';' || ch == '\n' || ch == '|' || ch == '&' {
				flush()
				if (ch == '|' || ch == '&') && i+1 < len(command) && command[i+1] == ch {
					i++
				}
				continue
			}
		}
		cur.WriteByte(ch)
	}
	flush()
	return groups
}

func tokenizeGroup(group string) []string {
	var tokens []string
	var cur strings.Builder
	inSingle := false
	inDouble := false
	escaped := false
	hasToken := false

	flush := func() {
		if hasToken {
			tokens = append(tokens, cur.String())
			cur.Reset()
			hasToken = false
		}
	}

	for i := 0; i < len(group); i++ {
		ch := group[i]
		if escaped {
			cur.WriteByte(ch)
			escaped = false
			hasToken = true
			continue
		}
		if !inSingle && ch == '\\' {
			escaped = true
			hasToken = true
			continue
		}
		if !inDouble && ch == '\'' {
			inSingle = !inSingle
			hasToken = true
			continue
		}
		if !inSingle && ch == '"' {
			inDouble = !inDouble
			hasToken = true
			continue
		}
		if !inSingle && !inDouble && (ch == ' ' || ch == '\t' || ch == '\r') {
			flush()
			continue
		}
		cur.WriteByte(ch)
		hasToken = true
	}
	flush()
	return tokens
}

func baseProg(token string) string {
	clean := strings.ReplaceAll(token, "\\", "/")
	base := strings.ToLower(filepath.Base(clean))
	base = strings.TrimSuffix(base, ".exe")
	base = strings.TrimSuffix(base, ".cmd")
	base = strings.TrimSuffix(base, ".bat")
	return base
}

func isEnvAssign(tok string) bool {
	eq := strings.IndexByte(tok, '=')
	if eq <= 0 {
		return false
	}
	for i := 0; i < eq; i++ {
		c := tok[i]
		if !((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_') {
			return false
		}
	}
	return true
}

func unwrapSegment(tokens []string) (Segment, []string) {
	idx := 0
	for idx < len(tokens) && isEnvAssign(tokens[idx]) {
		idx++
	}
	for idx < len(tokens) {
		prog := baseProg(tokens[idx])
		switch prog {
		case "sudo", "env", "command", "nohup", "time", "exec":
			idx++
			for idx < len(tokens) && (strings.HasPrefix(tokens[idx], "-") || isEnvAssign(tokens[idx])) {
				if prog == "sudo" && (tokens[idx] == "-u" || tokens[idx] == "-g") && idx+1 < len(tokens) {
					idx += 2
					continue
				}
				idx++
			}
			continue
		case "timeout":
			idx++
			for idx < len(tokens) && strings.HasPrefix(tokens[idx], "-") {
				idx++
			}
			if idx < len(tokens) {
				idx++
			}
			continue
		}
		break
	}
	if idx >= len(tokens) {
		return Segment{}, nil
	}
	prog := baseProg(tokens[idx])
	args := tokens[idx+1:]
	var nested []string
	switch prog {
	case "sh", "bash", "zsh", "dash", "ksh":
		for i := 0; i < len(args)-1; i++ {
			if args[i] == "-c" || args[i] == "-lc" || args[i] == "-ec" {
				nested = append(nested, args[i+1])
				break
			}
		}
	case "pwsh", "powershell":
		for i := 0; i < len(args)-1; i++ {
			lower := strings.ToLower(args[i])
			if lower == "-c" || lower == "-command" {
				nested = append(nested, args[i+1])
				break
			}
		}
	case "cmd":
		for i := 0; i < len(args)-1; i++ {
			if strings.EqualFold(args[i], "/c") {
				nested = append(nested, args[i+1])
				break
			}
		}
	}
	return Segment{Program: prog, Args: args}, nested
}
