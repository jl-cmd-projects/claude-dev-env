package policy

import (
	"path/filepath"
	"strings"
)

type Segment struct {
	Program string
	Args    []string
}

type heredocSpec struct {
	delimiter string
	stripTabs bool
	expand    bool
}

type splitResult struct {
	groups []string
	subs   []string
}

func ParseSegments(command string) []Segment {
	return parseSegmentsDepth(command, 0)
}

func parseSegmentsDepth(command string, depth int) []Segment {
	if depth > 4 || strings.TrimSpace(command) == "" {
		return nil
	}
	res := splitCommandGroups(command)
	var out []Segment
	for _, group := range res.groups {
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
	for _, sub := range res.subs {
		out = append(out, parseSegmentsDepth(sub, depth+1)...)
	}
	return out
}

func isLineContinuation(s string, i int) int {
	if i+1 < len(s) && s[i] == '\\' && s[i+1] == '\n' {
		return 2
	}
	if i+2 < len(s) && s[i] == '\\' && s[i+1] == '\r' && s[i+2] == '\n' {
		return 3
	}
	return 0
}

func isRedirAmp(command string, i int) bool {
	if i > 0 && (command[i-1] == '>' || command[i-1] == '<') {
		return true
	}
	return i+1 < len(command) && command[i+1] == '>'
}

func parseHeredocSpec(command string, pos int) (heredocSpec, int, bool) {
	i := pos
	stripTabs := false
	if i < len(command) && command[i] == '-' {
		stripTabs = true
		i++
	}
	for i < len(command) && (command[i] == ' ' || command[i] == '\t') {
		i++
	}
	var delim strings.Builder
	quoted := false
	inSingle := false
	inDouble := false
	inAnsi := false
	escaped := false
	for i < len(command) {
		ch := command[i]
		if escaped {
			delim.WriteByte(ch)
			escaped = false
			i++
			continue
		}
		if inAnsi {
			if ch == '\\' {
				escaped = true
				i++
				continue
			}
			if ch == '\'' {
				inAnsi = false
				i++
				continue
			}
			delim.WriteByte(ch)
			i++
			continue
		}
		if inSingle {
			if ch == '\'' {
				inSingle = false
				i++
				continue
			}
			delim.WriteByte(ch)
			i++
			continue
		}
		if inDouble {
			if ch == '\\' && i+1 < len(command) {
				escaped = true
				i++
				continue
			}
			if ch == '"' {
				inDouble = false
				i++
				continue
			}
			delim.WriteByte(ch)
			i++
			continue
		}
		if ch == '\\' {
			quoted = true
			escaped = true
			i++
			continue
		}
		if ch == '$' && i+1 < len(command) && command[i+1] == '\'' {
			quoted = true
			inAnsi = true
			i += 2
			continue
		}
		if ch == '\'' {
			quoted = true
			inSingle = true
			i++
			continue
		}
		if ch == '"' {
			quoted = true
			inDouble = true
			i++
			continue
		}
		if ch == ' ' || ch == '\t' || ch == '\r' || ch == '\n' || ch == ';' || ch == '|' || ch == '&' || ch == '<' || ch == '>' {
			break
		}
		delim.WriteByte(ch)
		i++
	}
	if delim.Len() == 0 {
		return heredocSpec{}, pos, false
	}
	return heredocSpec{
		delimiter: delim.String(),
		stripTabs: stripTabs,
		expand:    !quoted,
	}, i, true
}

func consumeHeredocBodies(command string, start int, specs []heredocSpec, subs *[]string) int {
	i := start
	for _, spec := range specs {
		var body strings.Builder
		for i < len(command) {
			lineEnd := strings.IndexByte(command[i:], '\n')
			var line string
			var next int
			if lineEnd < 0 {
				line = command[i:]
				next = len(command)
			} else {
				line = command[i : i+lineEnd]
				next = i + lineEnd + 1
			}
			trimmed := strings.TrimSuffix(line, "\r")
			check := trimmed
			if spec.stripTabs {
				check = strings.TrimLeft(check, "\t")
			}
			i = next
			if check == spec.delimiter {
				break
			}
			if spec.expand {
				body.WriteString(trimmed)
				body.WriteByte('\n')
			}
		}
		if spec.expand && body.Len() > 0 {
			*subs = append(*subs, extractSubstitutionsOnly(body.String())...)
		}
	}
	return i
}

func extractParenSubstitution(command string, start int) (string, int, bool) {
	i := start + 2
	depth := 1
	inSingle := false
	inDouble := false
	inAnsi := false
	escaped := false
	for i < len(command) {
		ch := command[i]
		if escaped {
			escaped = false
			i++
			continue
		}
		if !inSingle && !inAnsi {
			if skip := isLineContinuation(command, i); skip > 0 {
				i += skip
				continue
			}
		}
		if inAnsi {
			if ch == '\\' {
				escaped = true
			} else if ch == '\'' {
				inAnsi = false
			}
			i++
			continue
		}
		if inSingle {
			if ch == '\'' {
				inSingle = false
			}
			i++
			continue
		}
		if ch == '\\' {
			escaped = true
			i++
			continue
		}
		if !inDouble && ch == '$' && i+1 < len(command) && command[i+1] == '\'' {
			inAnsi = true
			i += 2
			continue
		}
		if !inDouble && ch == '\'' {
			inSingle = true
			i++
			continue
		}
		if ch == '"' {
			inDouble = !inDouble
			i++
			continue
		}
		if !inDouble {
			if ch == '(' {
				depth++
			} else if ch == ')' {
				depth--
				if depth == 0 {
					return command[start+2 : i], i, true
				}
			}
		}
		i++
	}
	return "", start, false
}

func extractBacktickSubstitution(command string, start int) (string, int, bool) {
	var inner strings.Builder
	i := start + 1
	for i < len(command) {
		ch := command[i]
		if ch == '\\' && i+1 < len(command) {
			next := command[i+1]
			if next == '`' || next == '\\' || next == '$' {
				inner.WriteByte(next)
				i += 2
				continue
			}
			if skip := isLineContinuation(command, i); skip > 0 {
				i += skip
				continue
			}
		}
		if ch == '`' {
			return inner.String(), i, true
		}
		inner.WriteByte(ch)
		i++
	}
	return "", start, false
}

func extractSubstitutionsOnly(text string) []string {
	var subs []string
	for i := 0; i < len(text); i++ {
		if text[i] == '\\' && i+1 < len(text) {
			i++
			continue
		}
		if text[i] == '$' && i+1 < len(text) && text[i+1] == '(' {
			if inner, end, ok := extractParenSubstitution(text, i); ok {
				if strings.HasPrefix(inner, "(") && strings.HasSuffix(inner, ")") {
					subs = append(subs, extractSubstitutionsOnly(inner[1:len(inner)-1])...)
				} else {
					subs = append(subs, inner)
				}
				i = end
				continue
			}
		}
		if text[i] == '`' {
			if inner, end, ok := extractBacktickSubstitution(text, i); ok {
				subs = append(subs, inner)
				i = end
				continue
			}
		}
	}
	return subs
}

func splitCommandGroups(command string) splitResult {
	var res splitResult
	var cur strings.Builder
	var pending []heredocSpec
	inSingle := false
	inDouble := false
	inAnsi := false
	escaped := false

	flush := func() {
		s := strings.TrimSpace(cur.String())
		if s != "" {
			res.groups = append(res.groups, s)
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
		if !inSingle && !inAnsi {
			if skip := isLineContinuation(command, i); skip > 0 {
				i += skip - 1
				continue
			}
		}
		if inAnsi {
			if ch == '\\' {
				cur.WriteByte(ch)
				escaped = true
				continue
			}
			if ch == '\'' {
				inAnsi = false
			}
			cur.WriteByte(ch)
			continue
		}
		if !inSingle && ch == '\\' {
			cur.WriteByte(ch)
			escaped = true
			continue
		}
		if !inSingle && ch == '$' && i+1 < len(command) && command[i+1] == '(' {
			if inner, end, ok := extractParenSubstitution(command, i); ok {
				if strings.HasPrefix(inner, "(") && strings.HasSuffix(inner, ")") {
					res.subs = append(res.subs, extractSubstitutionsOnly(inner[1:len(inner)-1])...)
				} else {
					res.subs = append(res.subs, inner)
				}
				cur.WriteString(command[i : end+1])
				i = end
				continue
			}
		}
		if !inSingle && ch == '`' {
			if inner, end, ok := extractBacktickSubstitution(command, i); ok {
				res.subs = append(res.subs, inner)
				cur.WriteString(command[i : end+1])
				i = end
				continue
			}
		}
		if !inSingle && !inDouble && ch == '$' && i+1 < len(command) && command[i+1] == '\'' {
			inAnsi = true
			cur.WriteString("$'")
			i++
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
				if len(pending) > 0 && i < len(command) && command[i] == '\n' {
					next := consumeHeredocBodies(command, i+1, pending, &res.subs)
					pending = nil
					i = next - 1
				}
				continue
			}
			if ch == '<' && i+1 < len(command) && command[i+1] == '<' {
				if i+2 < len(command) && command[i+2] == '<' {
					cur.WriteString("<<<")
					i += 2
					continue
				}
				if spec, end, ok := parseHeredocSpec(command, i+2); ok {
					pending = append(pending, spec)
					cur.WriteString(command[i:end])
					i = end - 1
					continue
				}
			}
			if ch == '\n' {
				flush()
				if len(pending) > 0 {
					next := consumeHeredocBodies(command, i+1, pending, &res.subs)
					pending = nil
					i = next - 1
				}
				continue
			}
			if ch == ';' || ch == '|' {
				flush()
				if ch == '|' && i+1 < len(command) && command[i+1] == '|' {
					i++
				}
				continue
			}
			if ch == '&' {
				if i+1 < len(command) && command[i+1] == '&' {
					flush()
					i++
					continue
				}
				if isRedirAmp(command, i) {
					cur.WriteByte(ch)
					continue
				}
				flush()
				continue
			}
		}
		cur.WriteByte(ch)
	}
	flush()
	return res
}

func tokenizeGroup(group string) []string {
	var tokens []string
	var cur strings.Builder
	inSingle := false
	inDouble := false
	inAnsi := false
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
		if !inSingle && !inAnsi {
			if skip := isLineContinuation(group, i); skip > 0 {
				i += skip - 1
				continue
			}
		}
		if inAnsi {
			if ch == '\\' {
				escaped = true
				hasToken = true
				continue
			}
			if ch == '\'' {
				inAnsi = false
				hasToken = true
				continue
			}
			cur.WriteByte(ch)
			hasToken = true
			continue
		}
		if !inSingle && ch == '\\' {
			escaped = true
			hasToken = true
			continue
		}
		if !inSingle && !inDouble && ch == '$' && i+1 < len(group) && group[i+1] == '\'' {
			inAnsi = true
			hasToken = true
			i++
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
