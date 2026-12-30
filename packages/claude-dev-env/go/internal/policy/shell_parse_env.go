package policy

import (
	"maps"
	"strings"
)

type parseEnv struct {
	vars       map[string]string
	funcs      map[string]string
	fdHeredocs map[string]string
	activeFDs  map[string]bool
	activeFns  map[string]bool
}

func newParseEnv() *parseEnv {
	return &parseEnv{
		vars:       map[string]string{},
		funcs:      map[string]string{},
		fdHeredocs: map[string]string{},
		activeFDs:  map[string]bool{},
		activeFns:  map[string]bool{},
	}
}

func (e *parseEnv) clone() *parseEnv {
	return &parseEnv{
		vars:       maps.Clone(e.vars),
		funcs:      maps.Clone(e.funcs),
		fdHeredocs: maps.Clone(e.fdHeredocs),
		activeFDs:  maps.Clone(e.activeFDs),
		activeFns:  maps.Clone(e.activeFns),
	}
}

type tokPiece struct {
	text         string
	quotedSingle bool
	quotedDouble bool
}

type richToken struct {
	text   string
	pieces []tokPiece
}

func tokenizeGroupRich(group string, st *parseState) []richToken {
	var tokens []richToken
	var cur strings.Builder
	var piece strings.Builder
	var pieces []tokPiece
	inSingle := false
	inDouble := false
	inAnsi := false
	escaped := false
	hasToken := false

	flushPiece := func(single bool, double bool) {
		if piece.Len() > 0 {
			pieces = append(pieces, tokPiece{text: piece.String(), quotedSingle: single, quotedDouble: double})
			piece.Reset()
		}
	}
	flushToken := func() {
		flushPiece(inSingle, inDouble)
		if hasToken {
			tokens = append(tokens, richToken{text: cur.String(), pieces: pieces})
			cur.Reset()
			pieces = nil
			hasToken = false
		}
	}

	for i := 0; i < len(group); i++ {
		if !st.tick() {
			break
		}
		ch := group[i]
		if escaped {
			cur.WriteByte(ch)
			piece.WriteByte(ch)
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
				decoded, next := decodeAnsiCEscape(group, i+1)
				cur.WriteString(decoded)
				piece.WriteString(decoded)
				hasToken = true
				i = next - 1
				continue
			}
			if ch == '\'' {
				flushPiece(true, false)
				inAnsi = false
				hasToken = true
				continue
			}
			cur.WriteByte(ch)
			piece.WriteByte(ch)
			hasToken = true
			continue
		}
		if !inSingle && ch == '\\' {
			escaped = true
			hasToken = true
			continue
		}
		if !inSingle && !inDouble && ch == '$' {
			if nb, ni, ok := peekAfterContinuations(group, i+1); ok && (nb == '\'' || nb == '"') {
				flushPiece(false, false)
				if nb == '\'' {
					inAnsi = true
				} else {
					inDouble = true
				}
				hasToken = true
				i = ni
				continue
			}
		}
		if !inDouble && ch == '\'' {
			flushPiece(inSingle, false)
			inSingle = !inSingle
			hasToken = true
			continue
		}
		if !inSingle && ch == '"' {
			flushPiece(false, inDouble)
			inDouble = !inDouble
			hasToken = true
			continue
		}
		if !inSingle && !inDouble && (ch == ' ' || ch == '\t' || ch == '\r') {
			flushToken()
			continue
		}
		cur.WriteByte(ch)
		piece.WriteByte(ch)
		hasToken = true
	}
	flushToken()
	return tokens
}

func isShellProgramName(prog string) bool {
	switch prog {
	case "sh", "bash", "zsh", "dash", "ksh":
		return true
	}
	return false
}

func isFuncName(tok string) bool {
	if tok == "" {
		return false
	}
	for i := 0; i < len(tok); i++ {
		c := tok[i]
		if !isIdentByte(c) && c != '-' {
			return false
		}
	}
	return true
}

func isAssignBuiltin(tok string) bool {
	switch tok {
	case "export", "local", "declare", "typeset", "readonly":
		return true
	}
	return false
}

func expandVarExpr(expr string, vars map[string]string, atCmdPos bool) string {
	var name string
	op := ""
	arg := ""
	if colonIdx := strings.Index(expr, ":-"); colonIdx > 0 {
		name, op, arg = expr[:colonIdx], ":-", expr[colonIdx+2:]
	} else if eqIdx := strings.Index(expr, ":="); eqIdx > 0 {
		name, op, arg = expr[:eqIdx], ":=", expr[eqIdx+2:]
	} else if plusIdx := strings.Index(expr, ":+"); plusIdx > 0 {
		name, op, arg = expr[:plusIdx], ":+", expr[plusIdx+2:]
	} else if dashIdx := strings.Index(expr, "-"); dashIdx > 0 {
		name, op, arg = expr[:dashIdx], "-", expr[dashIdx+1:]
	} else if eqIdx := strings.Index(expr, "="); eqIdx > 0 {
		name, op, arg = expr[:eqIdx], "=", expr[eqIdx+1:]
	} else {
		name = expr
	}
	if !isEnvAssignName(name) {
		return "${" + expr + "}"
	}
	val, isSet := vars[name]
	expandedArg := ""
	if arg != "" {
		expandedArg = expandInlineVars(arg, vars, atCmdPos && !isSet)
	}
	switch op {
	case ":-":
		if isSet && val != "" {
			return val
		}
		return expandedArg
	case "-":
		if isSet {
			return val
		}
		return expandedArg
	case ":=":
		if isSet && val != "" {
			return val
		}
		vars[name] = expandedArg
		return expandedArg
	case "=":
		if isSet {
			return val
		}
		vars[name] = expandedArg
		return expandedArg
	case ":+":
		if isSet && val != "" {
			return expandedArg
		}
		return ""
	default:
		if isSet && val != "" {
			return val
		}
		if atCmdPos && name == "SHELL" {
			return "sh"
		}
		return "$" + name
	}
}

func expandInlineVars(s string, vars map[string]string, atCmdPos bool) string {
	var out strings.Builder
	for i := 0; i < len(s); i++ {
		if s[i] != '$' {
			out.WriteByte(s[i])
			continue
		}
		if i+1 >= len(s) {
			out.WriteByte('$')
			continue
		}
		if s[i+1] == '{' {
			depth := 1
			j := i + 2
			for j < len(s) && depth > 0 {
				if s[j] == '{' {
					depth++
				} else if s[j] == '}' {
					depth--
					if depth == 0 {
						break
					}
				}
				j++
			}
			if depth == 0 {
				out.WriteString(expandVarExpr(s[i+2:j], vars, atCmdPos))
				i = j
				continue
			}
		}
		if (s[i+1] >= 'a' && s[i+1] <= 'z') || (s[i+1] >= 'A' && s[i+1] <= 'Z') || s[i+1] == '_' {
			j := i + 2
			for j < len(s) && isIdentByte(s[j]) {
				j++
			}
			name := s[i+1 : j]
			if val, isSet := vars[name]; isSet {
				out.WriteString(val)
			} else if atCmdPos && name == "SHELL" {
				out.WriteString("sh")
			} else {
				out.WriteString(s[i:j])
			}
			i = j - 1
			continue
		}
		out.WriteByte('$')
	}
	return out.String()
}

func expandRichToken(rt richToken, vars map[string]string, atCmdPos bool) (string, bool) {
	if len(rt.pieces) == 0 {
		return rt.text, false
	}
	var out strings.Builder
	hasUnquotedExpansion := false
	for idx, p := range rt.pieces {
		if p.quotedSingle {
			out.WriteString(p.text)
			continue
		}
		expanded := expandInlineVars(p.text, vars, atCmdPos && idx == 0)
		if !p.quotedDouble && expanded != p.text {
			hasUnquotedExpansion = true
		}
		out.WriteString(expanded)
	}
	return out.String(), hasUnquotedExpansion
}

func expandCommandTokens(rich []richToken, env *parseEnv) []string {
	result := make([]string, 0, len(rich))
	atCmdPos := true
	for _, rt := range rich {
		expanded, unquotedExpanded := expandRichToken(rt, env.vars, atCmdPos)
		if isRedirToken(expanded) {
			result = append(result, expanded)
			continue
		}
		if unquotedExpanded && strings.ContainsAny(expanded, " \t") {
			fields := strings.Fields(expanded)
			result = append(result, fields...)
			if len(fields) > 0 {
				atCmdPos = isWrapperToken(baseProg(fields[len(fields)-1]))
			}
			continue
		}
		result = append(result, expanded)
		if atCmdPos {
			if isEnvAssign(expanded) || isWrapperToken(baseProg(expanded)) {
				continue
			}
			if strings.HasPrefix(expanded, "-") {
				continue
			}
			atCmdPos = false
		}
	}
	return result
}

func isWrapperToken(prog string) bool {
	switch prog {
	case "sudo", "env", "command", "nohup", "time", "exec", "xargs":
		return true
	}
	return false
}

func isRedirOnlyTokens(tokens []string) bool {
	if len(tokens) == 0 {
		return false
	}
	for i := 0; i < len(tokens); i++ {
		if tokens[i] == "<<<" && i+1 < len(tokens) {
			i++
			continue
		}
		if !isRedirToken(tokens[i]) {
			return false
		}
	}
	return true
}

func isRedirToken(tok string) bool {
	if strings.HasPrefix(tok, "<") || strings.HasPrefix(tok, ">") || strings.HasPrefix(tok, "&>") || strings.HasPrefix(tok, "&<") {
		return true
	}
	if strings.HasPrefix(tok, "{") {
		if closeIdx := strings.IndexByte(tok, '}'); closeIdx > 1 && closeIdx+1 < len(tok) {
			rest := tok[closeIdx+1:]
			return strings.HasPrefix(rest, "<") || strings.HasPrefix(rest, ">")
		}
	}
	i := 0
	for i < len(tok) && tok[i] >= '0' && tok[i] <= '9' {
		i++
	}
	if i > 0 && i < len(tok) {
		return tok[i] == '<' || tok[i] == '>'
	}
	return false
}

func extractFDPrefix(tok string) string {
	if strings.HasPrefix(tok, "{") {
		if closeIdx := strings.IndexByte(tok, '}'); closeIdx > 1 {
			return tok[1:closeIdx]
		}
	}
	i := 0
	for i < len(tok) && tok[i] >= '0' && tok[i] <= '9' {
		i++
	}
	if i > 0 {
		return tok[:i]
	}
	return ""
}

func extractFDHereStrings(tokens []string) map[string]string {
	out := map[string]string{}
	for i := 0; i < len(tokens); i++ {
		tok := tokens[i]
		idx := strings.Index(tok, "<<<")
		if idx <= 0 {
			continue
		}
		fd := extractFDPrefix(tok[:idx])
		if fd == "" {
			continue
		}
		val := tok[idx+3:]
		if val == "" && i+1 < len(tokens) {
			val = tokens[i+1]
			i++
		}
		if val != "" {
			out[fd] = val
		}
	}
	return out
}

func extractClosedOrReassignedFDs(tokens []string) []string {
	var closed []string
	for _, tok := range tokens {
		fd := extractFDPrefix(tok)
		if fd == "" {
			continue
		}
		if strings.Contains(tok, "<&-") || (strings.Contains(tok, "<") && !strings.Contains(tok, "<<")) {
			closed = append(closed, fd)
		}
	}
	return closed
}

func extractHereStrings(tokens []string) []string {
	var out []string
	for i := 0; i < len(tokens); i++ {
		if tokens[i] == "<<<" && i+1 < len(tokens) {
			out = append(out, tokens[i+1])
			i++
			continue
		}
		if strings.HasPrefix(tokens[i], "<<<") && len(tokens[i]) > 3 {
			out = append(out, tokens[i][3:])
		}
	}
	return out
}

func normalizeFDRef(raw string, vars map[string]string) string {
	cleaned := strings.TrimSuffix(strings.TrimSpace(raw), "-")
	if strings.HasPrefix(cleaned, "${") && strings.HasSuffix(cleaned, "}") {
		name := cleaned[2 : len(cleaned)-1]
		if val, ok := vars[name]; ok && val != "" {
			return val
		}
		return name
	}
	if strings.HasPrefix(cleaned, "$") {
		name := cleaned[1:]
		if val, ok := vars[name]; ok && val != "" {
			return val
		}
		return name
	}
	return cleaned
}

func extractInputFDRefs(tokens []string, vars map[string]string) []string {
	var fds []string
	for i := 0; i < len(tokens); i++ {
		tok := tokens[i]
		if tok == "<&" && i+1 < len(tokens) {
			ref := normalizeFDRef(tokens[i+1], vars)
			if ref != "" {
				fds = append(fds, ref)
			}
			i++
			continue
		}
		if idx := strings.Index(tok, "<&"); idx >= 0 {
			raw := tok[idx+2:]
			if raw == "-" {
				continue
			}
			ref := normalizeFDRef(raw, vars)
			if ref != "" {
				fds = append(fds, ref)
			}
		}
	}
	return fds
}

func dashCScriptReadsStdin(script string, depth int, st *parseState, env *parseEnv) bool {
	if strings.TrimSpace(script) == "" {
		return false
	}
	segs := parseSegmentsDepthPipedWithEnv(script, depth+1, st, nil, "", false, env.clone())
	for _, s := range segs {
		switch s.Program {
		case "cat", "eval", "read", "sh", "bash", "zsh", "dash", "ksh":
			return true
		case ".", "source":
			for _, a := range s.Args {
				if a == "/dev/stdin" || a == "/dev/fd/0" || a == "-" {
					return true
				}
			}
		default:
			if strings.HasPrefix(s.Program, "$") {
				return true
			}
		}
	}
	return false
}

func shellConsumesStdin(seg Segment, nested []string, viaXargs bool, depth int, st *parseState, env *parseEnv) bool {
	if seg.Program == "eval" {
		if len(seg.Args) == 0 {
			return true
		}
		joined := strings.Join(seg.Args, " ")
		return strings.Contains(joined, "$(cat") || strings.Contains(joined, "`cat") || strings.HasPrefix(strings.TrimSpace(joined), "$")
	}
	if !isShellProgramName(seg.Program) {
		return false
	}
	if viaXargs {
		return true
	}
	hasDashC := false
	for _, a := range seg.Args {
		if a == "-s" {
			return true
		}
		if a == "-c" || a == "-lc" || a == "-ec" {
			hasDashC = true
		}
	}
	if !hasDashC {
		return true
	}
	for _, sub := range nested {
		if dashCScriptReadsStdin(sub, depth, st, env) {
			return true
		}
	}
	return false
}

func parseFuncDefHeader(groupText string) (string, string, byte, bool) {
	trimmed := strings.TrimSpace(groupText)
	hasFuncKeyword := false
	if strings.HasPrefix(trimmed, "function") && len(trimmed) > len("function") && (trimmed[len("function")] == ' ' || trimmed[len("function")] == '\t') {
		hasFuncKeyword = true
		trimmed = strings.TrimSpace(trimmed[len("function"):])
	}
	parenIdx := strings.Index(trimmed, "()")
	if parenIdx > 0 {
		name := strings.TrimSpace(trimmed[:parenIdx])
		if isFuncName(name) {
			rest := strings.TrimSpace(trimmed[parenIdx+2:])
			if strings.HasPrefix(rest, "{") {
				return name, strings.TrimSpace(rest[1:]), '}', true
			}
			if strings.HasPrefix(rest, "(") {
				return name, strings.TrimSpace(rest[1:]), ')', true
			}
			if rest == "" {
				return name, "", ')', true
			}
		}
	}
	if hasFuncKeyword {
		braceIdx := strings.IndexByte(trimmed, '{')
		if braceIdx > 0 {
			name := strings.TrimSpace(trimmed[:braceIdx])
			if isFuncName(name) {
				return name, strings.TrimSpace(trimmed[braceIdx+1:]), '}', true
			}
		}
	}
	return "", "", 0, false
}

func funcBodyRunsShell(fnName string, body string, depth int, st *parseState, env *parseEnv) bool {
	if strings.TrimSpace(body) == "" || env.activeFns[fnName] || depth >= maxParseDepth {
		return false
	}
	child := env.clone()
	child.activeFns[fnName] = true
	segs := parseSegmentsDepthPipedWithEnv(body, depth+1, st, nil, "", false, child)
	for _, s := range segs {
		if isShellProgramName(s.Program) || s.Program == "eval" {
			return true
		}
		if subBody, ok := child.funcs[s.Program]; ok && !child.activeFns[s.Program] {
			if funcBodyRunsShell(s.Program, subBody, depth+1, st, child) {
				return true
			}
		}
	}
	return false
}

func applyHeredocsAndFDs(group rawGroup, tokens []string, depth int, st *parseState, env *parseEnv) []Segment {
	var out []Segment
	for _, body := range group.heredocs {
		out = append(out, parseSegmentsDepthPipedWithEnv(body, depth+1, st, nil, "", false, env.clone())...)
	}
	for _, hs := range extractHereStrings(tokens) {
		out = append(out, parseSegmentsDepthPipedWithEnv(hs, depth+1, st, nil, "", false, env.clone())...)
	}
	for _, fd := range extractInputFDRefs(tokens, env.vars) {
		if env.activeFDs[fd] {
			continue
		}
		if body, ok := env.fdHeredocs[fd]; ok && body != "" {
			child := env.clone()
			child.activeFDs[fd] = true
			out = append(out, parseSegmentsDepthPipedWithEnv(body, depth+1, st, nil, "", false, child)...)
		}
	}
	return out
}

func extractTrailingFDPrefix(curText string) string {
	trimmed := curText
	if len(trimmed) > 0 && trimmed[len(trimmed)-1] == '}' {
		if openIdx := strings.LastIndexByte(trimmed, '{'); openIdx >= 0 && (openIdx == 0 || trimmed[openIdx-1] == ' ' || trimmed[openIdx-1] == '\t') {
			return trimmed[openIdx+1 : len(trimmed)-1]
		}
	}
	fdStart := len(trimmed)
	for fdStart > 0 && trimmed[fdStart-1] >= '0' && trimmed[fdStart-1] <= '9' {
		fdStart--
	}
	if fdStart < len(trimmed) && (fdStart == 0 || trimmed[fdStart-1] == ' ' || trimmed[fdStart-1] == '\t') {
		return trimmed[fdStart:]
	}
	return ""
}

func extractLeadingExecFDs(group rawGroup, tokens []string, env *parseEnv) {
	if len(tokens) == 0 || baseProg(tokens[0]) != "exec" {
		return
	}
	for _, fd := range extractClosedOrReassignedFDs(tokens) {
		delete(env.fdHeredocs, fd)
	}
	for i, body := range group.heredocs {
		if i < len(group.heredocFDs) && group.heredocFDs[i] != "" {
			env.fdHeredocs[group.heredocFDs[i]] = body
		}
	}
	for fd, val := range extractFDHereStrings(tokens) {
		env.fdHeredocs[fd] = val
	}
}
