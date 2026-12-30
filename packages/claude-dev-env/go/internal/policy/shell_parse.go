package policy

import (
	"strconv"
	"strings"
	"unicode/utf8"
)

const (
	maxParseDepth = 16
	maxParseSteps = 2_000_000
)

type Segment struct {
	Program      string
	Args         []string
	PipedArgs    []string
	XargsReplace string
}

type rawGroup struct {
	text          string
	pipedFromPrev bool
	heredocs      []string
	heredocFDs    []string
	openSubshell  int
	closeSubshell int
	openBrace     int
	closeBrace    int
}

type heredocSpec struct {
	delimiter string
	stripTabs bool
	expand    bool
	fd        string
}

type parseState struct {
	steps    int
	exceeded bool
	subs     []string
}

func (s *parseState) tick() bool {
	s.steps++
	if s.steps > maxParseSteps {
		s.exceeded = true
		return false
	}
	return true
}

func ParseSegments(command string) []Segment {
	segs, _ := ParseSegmentsChecked(command)
	return segs
}

func ParseSegmentsChecked(command string) ([]Segment, bool) {
	st := &parseState{}
	segs := parseSegmentsDepth(command, 0, st)
	return segs, st.exceeded
}

func parseSegmentsDepthPiped(command string, depth int, st *parseState, inheritedPipeArgs []string, inheritedReplace string, inheritedFromXargsEnv bool) []Segment {
	return parseSegmentsDepthPipedWithEnv(command, depth, st, inheritedPipeArgs, inheritedReplace, inheritedFromXargsEnv, newParseEnv())
}

func parseSegmentsDepthPipedWithEnv(command string, depth int, st *parseState, inheritedPipeArgs []string, inheritedReplace string, inheritedFromXargsEnv bool, env *parseEnv) []Segment {
	if st.exceeded || strings.TrimSpace(command) == "" {
		return nil
	}
	if depth > maxParseDepth {
		st.exceeded = true
		return nil
	}
	groups, subs := splitCommandGroups(command, st)
	var out []Segment
	var pipeArgs []string
	var pipeReplace string
	var pipeHeredocs []string
	var prevGroupHeredocsEligible bool
	activeFuncName := ""
	activeFuncClose := byte(0)
	activeFuncDepth := 0
	var activeFuncParts []string
	type loopFrame struct {
		hasShell     bool
		pipeHeredocs []string
	}
	var loopStack []loopFrame
	var envStack []*parseEnv
	var compoundShellStack []bool
	curEnv := env

	markEnclosingHasShell := func() {
		if len(loopStack) > 0 {
			loopStack[len(loopStack)-1].hasShell = true
		}
		if len(compoundShellStack) > 0 {
			compoundShellStack[len(compoundShellStack)-1] = true
		}
	}
	propagateEligible := func(eligible bool) {
		prevGroupHeredocsEligible = eligible
		if eligible {
			markEnclosingHasShell()
		}
	}
	popSubshells := func(count int) {
		for c := 0; c < count; c++ {
			eligible := false
			if len(compoundShellStack) > 0 {
				eligible = compoundShellStack[len(compoundShellStack)-1]
				compoundShellStack = compoundShellStack[:len(compoundShellStack)-1]
			}
			if len(envStack) > 0 {
				curEnv = envStack[len(envStack)-1]
				envStack = envStack[:len(envStack)-1]
			}
			propagateEligible(eligible)
		}
	}

	for _, group := range groups {
		if st.exceeded {
			break
		}
		if !group.pipedFromPrev {
			pipeArgs = inheritedPipeArgs
			pipeReplace = inheritedReplace
			pipeHeredocs = nil
		}
		for c := 0; c < group.openSubshell; c++ {
			envStack = append(envStack, curEnv)
			curEnv = curEnv.clone()
			compoundShellStack = append(compoundShellStack, false)
		}
		for c := 0; c < group.openBrace; c++ {
			compoundShellStack = append(compoundShellStack, false)
		}
		if activeFuncName != "" {
			cleaned := strings.TrimSpace(group.text)
			if activeFuncClose == ')' {
				activeFuncDepth += group.openSubshell
				if group.closeSubshell > 0 {
					activeFuncDepth -= group.closeSubshell
					if cleaned != "" && cleaned != ")" {
						activeFuncParts = append(activeFuncParts, cleaned)
					}
					if activeFuncDepth <= 0 {
						rem := -activeFuncDepth
						fnName := activeFuncName
						fnBody := strings.Join(activeFuncParts, "; ")
						activeFuncName = ""
						activeFuncClose = 0
						activeFuncDepth = 0
						activeFuncParts = nil
						popSubshells(rem + 1)
						curEnv.funcs[fnName] = fnBody
					}
					continue
				}
				if cleaned != "" {
					activeFuncParts = append(activeFuncParts, cleaned)
				}
				continue
			}
			if activeFuncClose == '}' {
				activeFuncDepth += group.openBrace
				if cleaned == "}" || strings.HasSuffix(cleaned, "}") {
					before := strings.TrimSpace(strings.TrimSuffix(cleaned, "}"))
					if before != "" {
						activeFuncParts = append(activeFuncParts, before)
						for i, body := range group.heredocs {
							delim := "CDE_FN_EOF"
							fd := ""
							if i < len(group.heredocFDs) {
								fd = group.heredocFDs[i]
							}
							if fd != "" {
								curEnv.fdHeredocs[fd] = body
							}
							activeFuncParts = append(activeFuncParts, "\n"+body+delim)
						}
					}
					activeFuncDepth--
					if activeFuncDepth <= 0 {
						curEnv.funcs[activeFuncName] = strings.Join(activeFuncParts, "; ")
						activeFuncName = ""
						activeFuncClose = 0
						activeFuncDepth = 0
						activeFuncParts = nil
						popSubshells(group.closeSubshell)
					}
					continue
				}
				if cleaned != "" {
					activeFuncParts = append(activeFuncParts, cleaned)
					for i, body := range group.heredocs {
						fd := ""
						if i < len(group.heredocFDs) {
							fd = group.heredocFDs[i]
						}
						if fd != "" {
							curEnv.fdHeredocs[fd] = body
						}
					}
				}
				continue
			}
			if cleaned != "" {
				activeFuncParts = append(activeFuncParts, cleaned)
			}
			continue
		}
		fnCandidate := strings.TrimSpace(group.text)
		for _, kw := range []string{"do ", "then ", "else "} {
			if strings.HasPrefix(fnCandidate, kw) {
				fnCandidate = strings.TrimSpace(fnCandidate[len(kw):])
			}
		}
		if fnName, fnRest, closeChar, isFn := parseFuncDefHeader(fnCandidate); isFn {
			closeStr := string(closeChar)
			if fnRest != "" && strings.HasSuffix(fnRest, closeStr) {
				body := strings.TrimSpace(strings.TrimSuffix(fnRest, closeStr))
				curEnv.funcs[fnName] = body
				popSubshells(group.closeSubshell)
				continue
			}
			if closeChar == ')' && group.closeSubshell > 0 && fnRest == "" {
				curEnv.funcs[fnName] = ""
				popSubshells(group.closeSubshell)
				continue
			}
			activeFuncName = fnName
			activeFuncClose = closeChar
			if closeChar == ')' {
				activeFuncDepth = 0
			} else {
				activeFuncDepth = 1 + group.openBrace
				for strings.HasPrefix(fnRest, "{") {
					activeFuncDepth++
					fnRest = strings.TrimSpace(fnRest[1:])
				}
			}
			activeFuncParts = nil
			if fnRest != "" {
				activeFuncParts = append(activeFuncParts, fnRest)
				if strings.HasPrefix(strings.TrimSpace(fnRest), "exec ") {
					for i, body := range group.heredocs {
						if i < len(group.heredocFDs) && group.heredocFDs[i] != "" {
							curEnv.fdHeredocs[group.heredocFDs[i]] = body
						}
					}
				}
			}
			continue
		}
		trimmedText := strings.TrimSpace(group.text)
		if trimmedText == "}" {
			eligible := false
			if len(compoundShellStack) > 0 {
				eligible = compoundShellStack[len(compoundShellStack)-1]
				compoundShellStack = compoundShellStack[:len(compoundShellStack)-1]
			}
			propagateEligible(eligible)
			popSubshells(group.closeSubshell)
			continue
		}
		loopCheck := trimmedText
		for _, kw := range []string{"do ", "then ", "else "} {
			if strings.HasPrefix(loopCheck, kw) {
				loopCheck = strings.TrimSpace(loopCheck[len(kw):])
			}
		}
		if strings.HasPrefix(loopCheck, "while ") || loopCheck == "while" ||
			strings.HasPrefix(loopCheck, "until ") || loopCheck == "until" ||
			strings.HasPrefix(loopCheck, "for ") || loopCheck == "for" ||
			strings.HasPrefix(loopCheck, "select ") || loopCheck == "select" {
			loopStack = append(loopStack, loopFrame{pipeHeredocs: append([]string(nil), pipeHeredocs...)})
		}
		rich := tokenizeGroupRich(group.text, st)
		if len(rich) == 0 {
			popSubshells(group.closeSubshell)
			continue
		}
		tokens := expandCommandTokens(rich, curEnv)
		extractLeadingExecFDs(group, tokens, curEnv)
		if isRedirOnlyTokens(tokens) {
			if prevGroupHeredocsEligible {
				out = append(out, applyHeredocsAndFDs(group, tokens, depth, st, curEnv)...)
			}
			popSubshells(group.closeSubshell)
			continue
		}
		if len(tokens) > 0 && isAssignBuiltin(tokens[0]) {
			for _, tok := range tokens[1:] {
				if strings.HasPrefix(tok, "-") || !isEnvAssign(tok) {
					continue
				}
				eq := strings.IndexByte(tok, '=')
				curEnv.vars[tok[:eq]] = tok[eq+1:]
			}
			prevGroupHeredocsEligible = false
			popSubshells(group.closeSubshell)
			continue
		}
		allAssigns := true
		for _, tok := range tokens {
			if !isEnvAssign(tok) {
				allAssigns = false
				break
			}
		}
		if allAssigns {
			for _, tok := range tokens {
				eq := strings.IndexByte(tok, '=')
				curEnv.vars[tok[:eq]] = tok[eq+1:]
			}
			prevGroupHeredocsEligible = false
			popSubshells(group.closeSubshell)
			continue
		}
		filteredTokens := make([]string, 0, len(tokens))
		for i := 0; i < len(tokens); i++ {
			tok := tokens[i]
			if tok == "<<<" && i+1 < len(tokens) {
				i++
				continue
			}
			if isRedirToken(tok) {
				continue
			}
			filteredTokens = append(filteredTokens, tok)
		}
		if len(filteredTokens) == 0 {
			popSubshells(group.closeSubshell)
			continue
		}
		if filteredTokens[0] == "done" {
			var frame loopFrame
			if len(loopStack) > 0 {
				frame = loopStack[len(loopStack)-1]
				loopStack = loopStack[:len(loopStack)-1]
			}
			if frame.hasShell {
				out = append(out, applyHeredocsAndFDs(group, tokens, depth, st, curEnv)...)
				for _, pipedBody := range frame.pipeHeredocs {
					out = append(out, parseSegmentsDepthPipedWithEnv(pipedBody, depth+1, st, nil, "", false, curEnv.clone())...)
				}
			}
			propagateEligible(frame.hasShell)
			popSubshells(group.closeSubshell)
			continue
		}
		if filteredTokens[0] == "do" || filteredTokens[0] == "then" || filteredTokens[0] == "else" {
			filteredTokens = filteredTokens[1:]
			if len(filteredTokens) == 0 {
				popSubshells(group.closeSubshell)
				continue
			}
		}
		seg, nested, viaXargs, xargsReplace := unwrapSegment(filteredTokens)
		var childPipeArgs []string
		childReplace := ""
		childFromXargsEnv := false
		if viaXargs && len(pipeArgs) > 0 {
			childPipeArgs = pipeArgs
			childReplace = xargsReplace
			if seg.Program == "" && len(nested) > 0 {
				childFromXargsEnv = true
			}
		} else if len(inheritedPipeArgs) > 0 && (seg.Program == "eval" || isShellProgramName(seg.Program)) {
			childPipeArgs = inheritedPipeArgs
			childReplace = inheritedReplace
			childFromXargsEnv = inheritedFromXargsEnv
		} else if inheritedFromXargsEnv && len(inheritedPipeArgs) > 0 && seg.Program == "" && len(nested) > 0 {
			childPipeArgs = inheritedPipeArgs
			childReplace = inheritedReplace
			childFromXargsEnv = true
		}
		if viaXargs && len(pipeArgs) > 0 && seg.Program == "rm" {
			seg.PipedArgs = pipeArgs
			seg.XargsReplace = xargsReplace
		} else if !viaXargs && len(inheritedPipeArgs) > 0 && seg.Program == "rm" && (inheritedReplace != "" || inheritedFromXargsEnv) {
			seg.PipedArgs = inheritedPipeArgs
			seg.XargsReplace = inheritedReplace
		}
		if seg.Program != "" {
			out = append(out, seg)
		}
		runsShell := shellConsumesStdin(seg, nested, viaXargs, depth, st, curEnv)
		if !runsShell && seg.Program != "" {
			if body, ok := curEnv.funcs[seg.Program]; ok && !curEnv.activeFns[seg.Program] {
				if funcBodyRunsShell(seg.Program, body, depth, st, curEnv) {
					runsShell = true
				}
				curEnv.activeFns[seg.Program] = true
				out = append(out, parseSegmentsDepthPipedWithEnv(body, depth+1, st, nil, "", false, curEnv)...)
				delete(curEnv.activeFns, seg.Program)
			}
		}
		if runsShell {
			markEnclosingHasShell()
		}
		prevGroupHeredocsEligible = runsShell
		if runsShell {
			markEnclosingHasShell()
			out = append(out, applyHeredocsAndFDs(group, tokens, depth, st, curEnv)...)
			for _, pipedBody := range pipeHeredocs {
				out = append(out, parseSegmentsDepthPipedWithEnv(pipedBody, depth+1, st, nil, "", false, curEnv.clone())...)
			}
		}
		var nestedOut []Segment
		for _, sub := range nested {
			passArgs := childPipeArgs
			passRepl := childReplace
			passFromXargsEnv := childFromXargsEnv
			if seg.Program == "eval" && len(pipeArgs) > 0 && !viaXargs {
				passArgs = pipeArgs
				passRepl = pipeReplace
			}
			nestedOut = append(nestedOut, parseSegmentsDepthPipedWithEnv(sub, depth+1, st, passArgs, passRepl, passFromXargsEnv, curEnv.clone())...)
		}
		out = append(out, nestedOut...)
		lastSeg := seg
		if lastSeg.Program == "" && len(nestedOut) > 0 {
			lastSeg = nestedOut[len(nestedOut)-1]
		}
		if lastSeg.Program == "echo" || lastSeg.Program == "printf" {
			pipeArgs = lastSeg.Args
			pipeReplace = ""
			pipeHeredocs = nil
		} else if lastSeg.Program == "cat" || lastSeg.Program == "tee" {
			if len(pipeArgs) == 0 {
				pipeArgs = inheritedPipeArgs
				pipeReplace = inheritedReplace
			}
			if len(group.heredocs) > 0 {
				pipeHeredocs = append(pipeHeredocs, group.heredocs...)
			}
			for _, hs := range extractHereStrings(tokens) {
				pipeHeredocs = append(pipeHeredocs, hs)
			}
			for _, fd := range extractInputFDRefs(tokens, curEnv.vars) {
				if body, ok := curEnv.fdHeredocs[fd]; ok && body != "" {
					pipeHeredocs = append(pipeHeredocs, body)
				}
			}
		} else {
			pipeArgs = nil
			pipeReplace = ""
			pipeHeredocs = nil
		}
		popSubshells(group.closeSubshell)
	}
	for _, sub := range subs {
		if st.exceeded {
			break
		}
		out = append(out, parseSegmentsDepthPipedWithEnv(sub, depth+1, st, nil, "", false, curEnv.clone())...)
	}
	return out
}

func parseSegmentsDepth(command string, depth int, st *parseState) []Segment {
	return parseSegmentsDepthPiped(command, depth, st, nil, "", false)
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

func peekAfterContinuations(s string, i int) (byte, int, bool) {
	for i < len(s) {
		if skip := isLineContinuation(s, i); skip > 0 {
			i += skip
			continue
		}
		return s[i], i, true
	}
	return 0, i, false
}

func isWordBoundaryForComment(s string, i int, curLen int, prevEscaped bool) bool {
	if curLen == 0 || i == 0 {
		return true
	}
	if prevEscaped {
		return false
	}
	prev := s[i-1]
	return prev == ' ' || prev == '\t' || prev == '\n' || prev == ';' || prev == '|' || prev == '&' || prev == '('
}

func isRedirAmp(command string, i int, prevEscaped bool) bool {
	if !prevEscaped && i > 0 && (command[i-1] == '>' || command[i-1] == '<') {
		return true
	}
	return i+1 < len(command) && command[i+1] == '>'
}

func isIdentByte(b byte) bool {
	return (b >= 'a' && b <= 'z') || (b >= 'A' && b <= 'Z') || (b >= '0' && b <= '9') || b == '_'
}

func isHexDigit(b byte) bool {
	return (b >= '0' && b <= '9') || (b >= 'a' && b <= 'f') || (b >= 'A' && b <= 'F')
}

func decodeAnsiCEscape(s string, i int) (string, int) {
	if i >= len(s) {
		return "", i
	}
	ch := s[i]
	switch ch {
	case 'a':
		return "\a", i + 1
	case 'b':
		return "\b", i + 1
	case 'e', 'E':
		return "\x1b", i + 1
	case 'f':
		return "\f", i + 1
	case 'n':
		return "\n", i + 1
	case 'r':
		return "\r", i + 1
	case 't':
		return "\t", i + 1
	case 'v':
		return "\v", i + 1
	case '\\', '\'', '"', '?':
		return string(ch), i + 1
	case 'x':
		end := i + 1
		for end < len(s) && end < i+3 && isHexDigit(s[end]) {
			end++
		}
		if end == i+1 {
			return `\x`, i + 1
		}
		val, err := strconv.ParseUint(s[i+1:end], 16, 8)
		if err != nil {
			return s[i:end], end
		}
		return string(byte(val)), end
	case 'u', 'U':
		maxDigits := 4
		if ch == 'U' {
			maxDigits = 8
		}
		end := i + 1
		for end < len(s) && end < i+1+maxDigits && isHexDigit(s[end]) {
			end++
		}
		if end == i+1 {
			return `\` + string(ch), i + 1
		}
		val, err := strconv.ParseUint(s[i+1:end], 16, 32)
		if err != nil || !utf8.ValidRune(rune(val)) {
			return s[i:end], end
		}
		return string(rune(val)), end
	case '0', '1', '2', '3', '4', '5', '6', '7':
		end := i
		for end < len(s) && end < i+3 && s[end] >= '0' && s[end] <= '7' {
			end++
		}
		val, err := strconv.ParseUint(s[i:end], 8, 8)
		if err != nil {
			return s[i:end], end
		}
		return string(byte(val)), end
	default:
		return `\` + string(ch), i + 1
	}
}

func isArithmeticParen(inner string) bool {
	if !strings.HasPrefix(inner, "(") || !strings.HasSuffix(inner, ")") {
		return false
	}
	depth := 0
	inSingle := false
	inDouble := false
	escaped := false
	for i := 0; i < len(inner); i++ {
		ch := inner[i]
		if escaped {
			escaped = false
			continue
		}
		if !inSingle && ch == '\\' {
			escaped = true
			continue
		}
		if !inDouble && ch == '\'' {
			inSingle = !inSingle
			continue
		}
		if !inSingle && ch == '"' {
			inDouble = !inDouble
			continue
		}
		if inSingle || inDouble {
			continue
		}
		if ch == '(' {
			depth++
		} else if ch == ')' {
			depth--
			if depth == 0 {
				return i == len(inner)-1
			}
		}
	}
	return false
}

func consumeBalancedArithmetic(command string, openIdx int, nestDepth int, st *parseState) (int, bool, bool) {
	depth := 2
	i := openIdx + 2
	inSingle := false
	inDouble := false
	inAnsi := false
	escaped := false
	for i < len(command) {
		if !st.tick() {
			return len(command) - 1, false, false
		}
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
		if ch == '$' {
			if nb, ni, ok := peekAfterContinuations(command, i+1); ok {
				if nb == '(' {
					if inner, end, found := extractParenSubstitution(command, ni, nestDepth+1, st); found {
						recordParenInner(inner, &st.subs, st)
						i = end + 1
						continue
					}
					return i, false, false
				}
				if !inDouble && nb == '\'' {
					inAnsi = true
					i = ni + 1
					continue
				}
			}
		}
		if ch == '`' {
			if inner, end, found := extractBacktickSubstitution(command, i, inDouble, st); found {
				st.subs = append(st.subs, inner)
				i = end + 1
				continue
			}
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
					return i, isArithmeticParen(command[openIdx+1 : i]), true
				}
			}
		}
		i++
	}
	return i, false, false
}

func recordParenInner(inner string, subs *[]string, st *parseState) {
	if isArithmeticParen(inner) {
		*subs = append(*subs, extractSubstitutionsOnly(inner[1:len(inner)-1], 0, st)...)
		return
	}
	*subs = append(*subs, inner)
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
	hasDelim := false
	inSingle := false
	inDouble := false
	inAnsi := false
	escaped := false
	for i < len(command) {
		ch := command[i]
		if !inSingle && !inAnsi {
			if skip := isLineContinuation(command, i); skip > 0 {
				i += skip
				continue
			}
		}
		if escaped {
			delim.WriteByte(ch)
			hasDelim = true
			escaped = false
			i++
			continue
		}
		if inAnsi {
			if ch == '\\' {
				decoded, next := decodeAnsiCEscape(command, i+1)
				delim.WriteString(decoded)
				hasDelim = true
				i = next
				continue
			}
			if ch == '\'' {
				inAnsi = false
				i++
				continue
			}
			delim.WriteByte(ch)
			hasDelim = true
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
			hasDelim = true
			i++
			continue
		}
		if inDouble {
			if ch == '\\' && i+1 < len(command) {
				next := command[i+1]
				if next == '$' || next == '`' || next == '"' || next == '\\' {
					delim.WriteByte(next)
					hasDelim = true
					i += 2
					continue
				}
				delim.WriteByte('\\')
				delim.WriteByte(next)
				hasDelim = true
				i += 2
				continue
			}
			if ch == '"' {
				inDouble = false
				i++
				continue
			}
			delim.WriteByte(ch)
			hasDelim = true
			i++
			continue
		}
		if ch == '\\' {
			quoted = true
			escaped = true
			hasDelim = true
			i++
			continue
		}
		if ch == '$' {
			if nb, ni, ok := peekAfterContinuations(command, i+1); ok && (nb == '\'' || nb == '"') {
				quoted = true
				hasDelim = true
				if nb == '\'' {
					inAnsi = true
				} else {
					inDouble = true
				}
				i = ni + 1
				continue
			}
		}
		if ch == '\'' {
			quoted = true
			hasDelim = true
			inSingle = true
			i++
			continue
		}
		if ch == '"' {
			quoted = true
			hasDelim = true
			inDouble = true
			i++
			continue
		}
		if ch == ' ' || ch == '\t' || ch == '\r' || ch == '\n' || ch == ';' || ch == '|' || ch == '&' || ch == '<' || ch == '>' || ch == ')' || ch == '(' {
			break
		}
		delim.WriteByte(ch)
		hasDelim = true
		i++
	}
	if !hasDelim {
		return heredocSpec{}, pos, false
	}
	return heredocSpec{
		delimiter: delim.String(),
		stripTabs: stripTabs,
		expand:    !quoted,
	}, i, true
}

func consumeHeredocBodies(command string, start int, specs []heredocSpec, subs *[]string, st *parseState) (int, []string) {
	i := start
	rawBodies := make([]string, 0, len(specs))
	for _, spec := range specs {
		var body strings.Builder
		var rawBody strings.Builder
		for i < len(command) {
			if !st.tick() {
				return len(command), rawBodies
			}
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
			rawBody.WriteString(trimmed)
			rawBody.WriteByte('\n')
			if spec.expand {
				body.WriteString(trimmed)
				body.WriteByte('\n')
			}
		}
		rawBodies = append(rawBodies, rawBody.String())
		if spec.expand && body.Len() > 0 && subs != nil {
			*subs = append(*subs, extractSubstitutionsOnly(body.String(), 0, st)...)
		}
	}
	return i, rawBodies
}

type caseFrame struct {
	sawIn     bool
	inPattern bool
	inBody    bool
}

func isShellWordChar(b byte) bool {
	return isIdentByte(b) || b == '-' || b == '/' || b == '.'
}

func isShellWordDelim(b byte) bool {
	return b == ' ' || b == '\t' || b == '\r' || b == '\n' || b == ';' || b == '|' || b == '&' || b == ')' || b == '(' || b == '<' || b == '>'
}

func isDelimitedWordEnd(s string, end int) bool {
	nb, _, ok := peekAfterContinuations(s, end)
	return !ok || isShellWordDelim(nb)
}

func readBareWord(s string, i int) (string, int) {
	var b strings.Builder
	j := i
	for j < len(s) {
		if skip := isLineContinuation(s, j); skip > 0 {
			j += skip
			continue
		}
		if !isShellWordChar(s[j]) {
			break
		}
		b.WriteByte(s[j])
		j++
	}
	return b.String(), j
}

func extractParenSubstitution(command string, openIdx int, nestDepth int, st *parseState) (string, int, bool) {
	if nestDepth > maxParseDepth {
		st.exceeded = true
		return "", openIdx, false
	}
	if openIdx+1 < len(command) && command[openIdx+1] == '(' {
		before := len(st.subs)
		if end, isArith, found := consumeBalancedArithmetic(command, openIdx, nestDepth, st); found && isArith {
			st.subs = st.subs[:before]
			return command[openIdx+1 : end], end, true
		}
		st.subs = st.subs[:before]
	}
	i := openIdx + 1
	depth := 1
	inSingle := false
	inDouble := false
	inAnsi := false
	escaped := false
	prevEscaped := false
	atCmdPos := true
	atWordStart := true
	var pending []heredocSpec
	var cases []caseFrame

	for i < len(command) {
		if !st.tick() {
			return "", openIdx, false
		}
		ch := command[i]
		if escaped {
			escaped = false
			prevEscaped = true
			i++
			continue
		}
		if !inSingle && !inAnsi {
			if skip := isLineContinuation(command, i); skip > 0 {
				i += skip
				prevEscaped = false
				continue
			}
		}
		if inAnsi {
			if ch == '\\' {
				escaped = true
			} else if ch == '\'' {
				inAnsi = false
			}
			prevEscaped = false
			i++
			continue
		}
		if inSingle {
			if ch == '\'' {
				inSingle = false
			}
			prevEscaped = false
			i++
			continue
		}
		if ch == '\\' {
			escaped = true
			atCmdPos = false
			atWordStart = false
			prevEscaped = false
			i++
			continue
		}
		if ch == '$' {
			if nb, ni, ok := peekAfterContinuations(command, i+1); ok {
				if nb == '(' {
					if _, end, found := extractParenSubstitution(command, ni, nestDepth+1, st); found {
						i = end + 1
						atCmdPos = false
						atWordStart = false
						prevEscaped = false
						continue
					}
					return "", openIdx, false
				}
				if !inDouble && nb == '\'' {
					inAnsi = true
					atCmdPos = false
					atWordStart = false
					prevEscaped = false
					i = ni + 1
					continue
				}
			}
		}
		if ch == '`' {
			if _, end, found := extractBacktickSubstitution(command, i, inDouble, st); found {
				i = end + 1
				atCmdPos = false
				atWordStart = false
				prevEscaped = false
				continue
			}
			return "", openIdx, false
		}
		if !inDouble && ch == '\'' {
			inSingle = true
			atCmdPos = false
			atWordStart = false
			prevEscaped = false
			i++
			continue
		}
		if ch == '"' {
			inDouble = !inDouble
			atCmdPos = false
			atWordStart = false
			prevEscaped = false
			i++
			continue
		}
		if inDouble {
			prevEscaped = false
			i++
			continue
		}
		if ch == '#' && isWordBoundaryForComment(command, i, i-(openIdx+1), prevEscaped) {
			for i < len(command) && command[i] != '\n' {
				i++
			}
			if len(pending) > 0 && i < len(command) && command[i] == '\n' {
				i, _ = consumeHeredocBodies(command, i+1, pending, nil, st)
				pending = nil
				atCmdPos = true
				atWordStart = true
				prevEscaped = false
				continue
			}
			prevEscaped = false
			continue
		}
		if ch == '<' && i+1 < len(command) && command[i+1] == '<' {
			if i+2 < len(command) && command[i+2] == '<' {
				i += 3
				atWordStart = false
				prevEscaped = false
				continue
			}
			if spec, end, ok := parseHeredocSpec(command, i+2); ok {
				pending = append(pending, spec)
				i = end
				atCmdPos = false
				atWordStart = false
				prevEscaped = false
				continue
			}
		}
		if ch == '\n' {
			if len(pending) > 0 {
				i, _ = consumeHeredocBodies(command, i+1, pending, nil, st)
				pending = nil
				atCmdPos = true
				atWordStart = true
				prevEscaped = false
				continue
			}
			atCmdPos = true
			atWordStart = true
			prevEscaped = false
			i++
			continue
		}
		if ch == ';' {
			if len(cases) > 0 && cases[len(cases)-1].inBody && i+1 < len(command) && command[i+1] == ';' {
				top := &cases[len(cases)-1]
				top.inBody = false
				top.inPattern = true
				i += 2
				if i < len(command) && command[i] == '&' {
					i++
				}
				atCmdPos = true
				atWordStart = true
				prevEscaped = false
				continue
			}
			if len(cases) > 0 && cases[len(cases)-1].inBody && i+1 < len(command) && command[i+1] == '&' {
				top := &cases[len(cases)-1]
				top.inBody = false
				top.inPattern = true
				i += 2
				atCmdPos = true
				atWordStart = true
				prevEscaped = false
				continue
			}
			atCmdPos = true
			atWordStart = true
			prevEscaped = false
			i++
			continue
		}
		if ch == '|' || ch == '&' {
			if !isRedirAmp(command, i, prevEscaped) {
				atCmdPos = true
			}
			atWordStart = true
			prevEscaped = false
			i++
			continue
		}
		if ch == ' ' || ch == '\t' || ch == '\r' {
			atWordStart = true
			prevEscaped = false
			i++
			continue
		}
		if atCmdPos && (ch == '{' || ch == '!') {
			atWordStart = true
			prevEscaped = false
			i++
			continue
		}
		if isShellWordChar(ch) {
			word, end := readBareWord(command, i)
			isWholeWord := atWordStart && isDelimitedWordEnd(command, end)
			if isWholeWord && len(cases) > 0 {
				top := &cases[len(cases)-1]
				if !top.sawIn && word == "in" {
					top.sawIn = true
					top.inPattern = true
					atCmdPos = false
					atWordStart = false
					prevEscaped = false
					i = end
					continue
				}
				if top.sawIn && word == "esac" && (top.inPattern || atCmdPos) {
					cases = cases[:len(cases)-1]
					atCmdPos = false
					atWordStart = false
					prevEscaped = false
					i = end
					continue
				}
			}
			if isWholeWord && atCmdPos && word == "case" {
				cases = append(cases, caseFrame{})
				atCmdPos = false
				atWordStart = false
				prevEscaped = false
				i = end
				continue
			}
			if isWholeWord && atCmdPos && (word == "if" || word == "then" || word == "else" || word == "elif" || word == "while" || word == "until" || word == "do" || word == "time") {
				atCmdPos = true
				atWordStart = false
				prevEscaped = false
				i = end
				continue
			}
			atCmdPos = false
			atWordStart = false
			prevEscaped = false
			i = end
			continue
		}
		if ch == '(' {
			if len(cases) > 0 && cases[len(cases)-1].inPattern {
				atWordStart = true
				prevEscaped = false
				i++
				continue
			}
			if i+1 < len(command) && command[i+1] == '(' {
				before := len(st.subs)
				if end, isArith, found := consumeBalancedArithmetic(command, i, nestDepth+1, st); found && isArith {
					st.subs = st.subs[:before]
					i = end + 1
					atCmdPos = false
					atWordStart = false
					prevEscaped = false
					continue
				}
				st.subs = st.subs[:before]
			}
			depth++
			atCmdPos = true
			atWordStart = true
			prevEscaped = false
			i++
			continue
		}
		if ch == ')' {
			if len(cases) > 0 && cases[len(cases)-1].inPattern {
				top := &cases[len(cases)-1]
				top.inPattern = false
				top.inBody = true
				atCmdPos = true
				atWordStart = true
				prevEscaped = false
				i++
				continue
			}
			depth--
			if depth == 0 {
				return command[openIdx+1 : i], i, true
			}
			atCmdPos = false
			atWordStart = false
			prevEscaped = false
			i++
			continue
		}
		atCmdPos = false
		atWordStart = false
		prevEscaped = false
		i++
	}
	return "", openIdx, false
}

func extractBacktickSubstitution(command string, start int, inDouble bool, st *parseState) (string, int, bool) {
	var inner strings.Builder
	i := start + 1
	for i < len(command) {
		if !st.tick() {
			return "", start, false
		}
		ch := command[i]
		if ch == '\\' && i+1 < len(command) {
			next := command[i+1]
			if next == '`' || next == '\\' || next == '$' || (inDouble && next == '"') {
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

func extractSubstitutionsOnly(text string, depth int, st *parseState) []string {
	if st.exceeded {
		return nil
	}
	if depth > maxParseDepth {
		st.exceeded = true
		return nil
	}
	var subs []string
	for i := 0; i < len(text); i++ {
		if !st.tick() {
			return subs
		}
		if skip := isLineContinuation(text, i); skip > 0 {
			i += skip - 1
			continue
		}
		if text[i] == '\\' && i+1 < len(text) {
			i++
			continue
		}
		if text[i] == '$' {
			if nb, ni, ok := peekAfterContinuations(text, i+1); ok && nb == '(' {
				if inner, end, found := extractParenSubstitution(text, ni, depth, st); found {
					if isArithmeticParen(inner) {
						subs = append(subs, extractSubstitutionsOnly(inner[1:len(inner)-1], depth+1, st)...)
					} else {
						subs = append(subs, inner)
					}
					i = end
					continue
				}
				return subs
			}
		}
		if text[i] == '`' {
			if inner, end, found := extractBacktickSubstitution(text, i, false, st); found {
				subs = append(subs, inner)
				i = end
				continue
			}
		}
	}
	return subs
}

func splitCommandGroups(command string, st *parseState) ([]rawGroup, []string) {
	var groups []rawGroup
	var subs []string
	var cur strings.Builder
	var pending []heredocSpec
	pendingGroupIdx := -1
	pendingOpenSubshell := 0
	pendingOpenBrace := 0
	inSingle := false
	inDouble := false
	inAnsi := false
	escaped := false
	prevEscaped := false
	parenScanExhausted := false
	nextPiped := false

	attachHeredocs := func(bodies []string, specs []heredocSpec) {
		if pendingGroupIdx >= 0 && pendingGroupIdx < len(groups) {
			groups[pendingGroupIdx].heredocs = append(groups[pendingGroupIdx].heredocs, bodies...)
			for _, sp := range specs {
				groups[pendingGroupIdx].heredocFDs = append(groups[pendingGroupIdx].heredocFDs, sp.fd)
			}
		}
	}

	flush := func(pipedAfter bool) {
		s := strings.TrimSpace(cur.String())
		if s != "" {
			groups = append(groups, rawGroup{
				text:          s,
				pipedFromPrev: nextPiped,
				openSubshell:  pendingOpenSubshell,
				openBrace:     pendingOpenBrace,
			})
			pendingOpenSubshell = 0
			pendingOpenBrace = 0
			if len(pending) > 0 && pendingGroupIdx < 0 {
				pendingGroupIdx = len(groups) - 1
			}
			nextPiped = pipedAfter
		} else if pipedAfter {
			nextPiped = true
		}
		cur.Reset()
	}

	for i := 0; i < len(command); i++ {
		if !st.tick() {
			break
		}
		ch := command[i]
		if escaped {
			cur.WriteByte(ch)
			escaped = false
			prevEscaped = true
			continue
		}
		if !inSingle && !inAnsi {
			if skip := isLineContinuation(command, i); skip > 0 {
				i += skip - 1
				prevEscaped = false
				continue
			}
		}
		if inAnsi {
			if ch == '\\' {
				cur.WriteByte(ch)
				escaped = true
				prevEscaped = false
				continue
			}
			if ch == '\'' {
				inAnsi = false
			}
			cur.WriteByte(ch)
			prevEscaped = false
			continue
		}
		if !inSingle && ch == '\\' {
			cur.WriteByte(ch)
			escaped = true
			prevEscaped = false
			continue
		}
		if !inSingle && ch == '$' {
			if nb, ni, ok := peekAfterContinuations(command, i+1); ok {
				if nb == '(' && !parenScanExhausted {
					if inner, end, found := extractParenSubstitution(command, ni, 0, st); found {
						recordParenInner(inner, &subs, st)
						cur.WriteString(command[i : end+1])
						i = end
						prevEscaped = false
						continue
					}
					parenScanExhausted = true
				}
				if !inDouble && (nb == '\'' || nb == '"') {
					if nb == '\'' {
						inAnsi = true
						cur.WriteString("$'")
					} else {
						inDouble = true
						cur.WriteString(`$"`)
					}
					i = ni
					prevEscaped = false
					continue
				}
			}
		}
		if !inSingle && ch == '`' {
			if inner, end, found := extractBacktickSubstitution(command, i, inDouble, st); found {
				subs = append(subs, inner)
				cur.WriteString(command[i : end+1])
				i = end
				prevEscaped = false
				continue
			}
		}
		if !inDouble && ch == '\'' {
			inSingle = !inSingle
			cur.WriteByte(ch)
			prevEscaped = false
			continue
		}
		if !inSingle && ch == '"' {
			inDouble = !inDouble
			cur.WriteByte(ch)
			prevEscaped = false
			continue
		}
		if !inSingle && !inDouble {
			if ch == '#' && isWordBoundaryForComment(command, i, cur.Len(), prevEscaped) {
				for i < len(command) && command[i] != '\n' {
					i++
				}
				flush(false)
				if len(pending) > 0 && i < len(command) && command[i] == '\n' {
					next, bodies := consumeHeredocBodies(command, i+1, pending, &subs, st)
					attachHeredocs(bodies, pending)
					pending = nil
					pendingGroupIdx = -1
					i = next - 1
				}
				prevEscaped = false
				continue
			}
			if ch == '(' && i+1 < len(command) && command[i+1] == '(' {
				before := len(st.subs)
				end, isArith, found := consumeBalancedArithmetic(command, i, 0, st)
				if found && isArith {
					if len(st.subs) > before {
						subs = append(subs, st.subs[before:]...)
					}
					st.subs = st.subs[:before]
					flush(false)
					i = end
					prevEscaped = false
					continue
				}
				st.subs = st.subs[:before]
			}
			if ch == '<' && i+1 < len(command) && command[i+1] == '<' {
				if i+2 < len(command) && command[i+2] == '<' {
					cur.WriteString("<<<")
					i += 2
					prevEscaped = false
					continue
				}
				if spec, end, ok := parseHeredocSpec(command, i+2); ok {
					curText := cur.String()
					spec.fd = extractTrailingFDPrefix(curText)
					pending = append(pending, spec)
					if pendingGroupIdx < 0 {
						pendingGroupIdx = len(groups)
					}
					cur.WriteString(command[i:end])
					i = end - 1
					prevEscaped = false
					continue
				}
			}
			if ch == '\n' {
				flush(false)
				if len(pending) > 0 {
					next, bodies := consumeHeredocBodies(command, i+1, pending, &subs, st)
					attachHeredocs(bodies, pending)
					pending = nil
					pendingGroupIdx = -1
					i = next - 1
				}
				prevEscaped = false
				continue
			}
			if ch == '(' && i+1 < len(command) && command[i+1] == ')' {
				trimmedCur := strings.TrimSpace(cur.String())
				trimmedName := trimmedCur
				for _, kw := range []string{"do ", "then ", "else "} {
					if strings.HasPrefix(trimmedName, kw) {
						trimmedName = strings.TrimSpace(trimmedName[len(kw):])
					}
				}
				if strings.HasPrefix(trimmedName, "function") && len(trimmedName) > len("function") && (trimmedName[len("function")] == ' ' || trimmedName[len("function")] == '\t') {
					trimmedName = strings.TrimSpace(trimmedName[len("function"):])
				}
				if trimmedName != "" && isFuncName(trimmedName) {
					cur.WriteString("()")
					i++
					prevEscaped = false
					continue
				}
			}
			if ch == ';' || ch == '|' || ch == '(' || ch == ')' {
				isSinglePipe := ch == '|' && !(i+1 < len(command) && command[i+1] == '|')
				flush(isSinglePipe)
				if ch == '(' {
					pendingOpenSubshell++
				} else if ch == ')' && len(groups) > 0 {
					groups[len(groups)-1].closeSubshell++
				} else if ch == ';' {
					nextPiped = false
				} else if ch == '|' && !isSinglePipe {
					nextPiped = false
					i++
				}
				prevEscaped = false
				continue
			}
			if ch == '{' && strings.TrimSpace(cur.String()) == "" {
				pendingOpenBrace++
				prevEscaped = false
				continue
			}
			if ch == '}' && strings.TrimSpace(cur.String()) == "" {
				groups = append(groups, rawGroup{text: "}", closeBrace: 1})
				prevEscaped = false
				continue
			}
			if ch == '&' {
				if i+1 < len(command) && command[i+1] == '&' {
					flush(false)
					i++
					prevEscaped = false
					continue
				}
				if isRedirAmp(command, i, prevEscaped) {
					cur.WriteByte(ch)
					prevEscaped = false
					continue
				}
				flush(false)
				prevEscaped = false
				continue
			}
		}
		cur.WriteByte(ch)
		prevEscaped = false
	}
	flush(false)
	return groups, subs
}

func tokenizeGroup(group string, st *parseState) []string {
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
		if !st.tick() {
			break
		}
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
				decoded, next := decodeAnsiCEscape(group, i+1)
				cur.WriteString(decoded)
				hasToken = true
				i = next - 1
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
		if !inSingle && !inDouble && ch == '$' {
			if nb, ni, ok := peekAfterContinuations(group, i+1); ok && (nb == '\'' || nb == '"') {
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
	base := token
	if idx := strings.LastIndexAny(clean, "/"); idx >= 0 {
		base = clean[idx+1:]
	}
	base = strings.ToLower(base)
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
		if !isIdentByte(c) {
			return false
		}
	}
	return true
}

func shellQuoteToken(tok string) string {
	if tok == "" {
		return "''"
	}
	needsQuote := false
	for i := 0; i < len(tok); i++ {
		c := tok[i]
		if c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\'' || c == '"' || c == '\\' || c == ';' || c == '|' || c == '&' || c == '(' || c == ')' || c == '<' || c == '>' || c == '$' || c == '`' || c == '#' {
			needsQuote = true
			break
		}
	}
	if !needsQuote {
		return tok
	}
	return "'" + strings.ReplaceAll(tok, "'", `'\''`) + "'"
}

func shellJoin(tokens []string) string {
	quoted := make([]string, len(tokens))
	for i, tok := range tokens {
		quoted[i] = shellQuoteToken(tok)
	}
	return strings.Join(quoted, " ")
}

func isFindValuePredicate(arg string) bool {
	switch arg {
	case "-name", "-iname", "-path", "-ipath", "-wholename", "-iwholename",
		"-regex", "-iregex", "-lname", "-ilname", "-type", "-xtype",
		"-perm", "-user", "-group", "-uid", "-gid", "-size",
		"-mtime", "-mmin", "-atime", "-amin", "-ctime", "-cmin",
		"-newer", "-anewer", "-cnewer", "-maxdepth", "-mindepth",
		"-printf", "-fprintf", "-fprint", "-fprint0", "-fls",
		"-fstype", "-samefile", "-inum", "-links", "-context":
		return true
	}
	return false
}

func extractFindExecCommands(args []string) []string {
	var nested []string
	for i := 0; i < len(args); i++ {
		if isFindValuePredicate(args[i]) && i+1 < len(args) {
			i++
			continue
		}
		switch args[i] {
		case "-exec", "-execdir", "-ok", "-okdir":
			start := i + 1
			j := start
			for j < len(args) {
				if args[j] == ";" {
					break
				}
				if args[j] == "+" && j > start && args[j-1] == "{}" {
					break
				}
				j++
			}
			if j > start {
				nested = append(nested, shellJoin(args[start:j]))
			}
			i = j
		}
	}
	return nested
}

func splitStartProcessArgToken(raw string) []string {
	trimmed := strings.TrimSpace(raw)
	if trimmed == "" {
		return nil
	}
	if strings.Contains(trimmed, ",") {
		var parts []string
		for _, part := range strings.Split(trimmed, ",") {
			p := strings.TrimSpace(part)
			if p != "" {
				parts = append(parts, p)
			}
		}
		return parts
	}
	return []string{trimmed}
}

func extractStartProcessCommand(args []string) string {
	var filePath string
	var argParts []string
	appendArgVal := func(val string) {
		trimmed := strings.TrimSpace(val)
		if trimmed == "" || trimmed == "," {
			return
		}
		if strings.ContainsAny(trimmed, " \t") {
			argParts = append(argParts, strings.Fields(trimmed)...)
			return
		}
		argParts = append(argParts, splitStartProcessArgToken(trimmed)...)
	}
	consumeArgList := func(i int, initial string) int {
		curVal := initial
		appendArgVal(curVal)
		for i+1 < len(args) {
			trimmedCur := strings.TrimSpace(curVal)
			trimmedNext := strings.TrimSpace(args[i+1])
			if strings.HasSuffix(trimmedCur, ",") || strings.HasPrefix(trimmedNext, ",") {
				i++
				curVal = args[i]
				appendArgVal(curVal)
				continue
			}
			break
		}
		return i
	}
	for i := 0; i < len(args); i++ {
		tok := args[i]
		lower := strings.ToLower(tok)
		attached := ""
		hasAttached := false
		if colon := strings.IndexByte(lower, ':'); colon > 0 && strings.HasPrefix(lower, "-") {
			attached = tok[colon+1:]
			lower = lower[:colon]
			hasAttached = true
		}
		if lower == "-filepath" || lower == "-fp" {
			if hasAttached {
				filePath = attached
			} else if i+1 < len(args) {
				filePath = args[i+1]
				i++
			}
			continue
		}
		if lower == "-argumentlist" || lower == "-args" {
			if hasAttached {
				i = consumeArgList(i, attached)
				continue
			}
			if i+1 < len(args) {
				i++
				i = consumeArgList(i, args[i])
			}
			continue
		}
		if strings.HasPrefix(tok, "-") {
			if !hasAttached && (lower == "-workingdirectory" || lower == "-windowstyle" || lower == "-verb" || lower == "-credential" ||
				lower == "-environment" || lower == "-redirectstandardinput" || lower == "-redirectstandardoutput" || lower == "-redirectstandarderror") && i+1 < len(args) {
				i++
			}
			continue
		}
		if filePath == "" {
			filePath = tok
		}
	}
	if filePath == "" {
		return ""
	}
	return shellJoin(append([]string{filePath}, argParts...))
}

func unwrapSegment(tokens []string) (Segment, []string, bool, string) {
	idx := 0
	viaXargs := false
	xargsReplace := ""
	for idx < len(tokens) && isEnvAssign(tokens[idx]) {
		idx++
	}
	for idx < len(tokens) {
		prog := baseProg(tokens[idx])
		switch prog {
		case "sudo", "env", "command", "nohup", "time", "exec":
			idx++
			for idx < len(tokens) && (strings.HasPrefix(tokens[idx], "-") || isEnvAssign(tokens[idx])) {
				opt := tokens[idx]
				if prog == "env" && (opt == "-S" || opt == "--split-string" || strings.HasPrefix(opt, "--split-string=")) {
					splitVal := ""
					tailStart := idx + 1
					if strings.HasPrefix(opt, "--split-string=") {
						splitVal = strings.TrimPrefix(opt, "--split-string=")
					} else if idx+1 < len(tokens) {
						splitVal = tokens[idx+1]
						tailStart = idx + 2
					}
					rebuilt := "env " + splitVal
					if tailStart < len(tokens) {
						rebuilt += " " + shellJoin(tokens[tailStart:])
					}
					return Segment{}, []string{rebuilt}, viaXargs, xargsReplace
				}
				if ((prog == "sudo" && (opt == "-u" || opt == "-g")) ||
					(prog == "env" && (opt == "-u" || opt == "-C" || opt == "--unset" || opt == "--chdir"))) && idx+1 < len(tokens) {
					idx += 2
					continue
				}
				idx++
			}
			continue
		case "coproc":
			idx++
			if idx+1 < len(tokens) && tokens[idx+1] == "{" && isEnvAssignName(tokens[idx]) {
				idx++
			}
			if idx < len(tokens) && tokens[idx] == "{" {
				idx++
				end := len(tokens)
				for end > idx && tokens[end-1] == "}" {
					end--
				}
				if end > idx {
					return Segment{}, []string{shellJoin(tokens[idx:end])}, viaXargs, xargsReplace
				}
				return Segment{}, nil, viaXargs, xargsReplace
			}
			continue
		case "nice":
			idx++
			for idx < len(tokens) && strings.HasPrefix(tokens[idx], "-") {
				if (tokens[idx] == "-n" || tokens[idx] == "--adjustment") && idx+1 < len(tokens) {
					idx += 2
					continue
				}
				idx++
			}
			continue
		case "timeout":
			idx++
			for idx < len(tokens) && strings.HasPrefix(tokens[idx], "-") {
				if (tokens[idx] == "-k" || tokens[idx] == "-s" || tokens[idx] == "--kill-after" || tokens[idx] == "--signal") && idx+1 < len(tokens) {
					idx += 2
					continue
				}
				idx++
			}
			if idx < len(tokens) {
				idx++
			}
			continue
		case "xargs":
			viaXargs = true
			idx++
			for idx < len(tokens) && strings.HasPrefix(tokens[idx], "-") {
				opt := tokens[idx]
				if opt == "-I" && idx+1 < len(tokens) {
					xargsReplace = tokens[idx+1]
					idx += 2
					continue
				}
				if strings.HasPrefix(opt, "-I") && len(opt) > 2 {
					xargsReplace = opt[2:]
					idx++
					continue
				}
				if opt == "--replace" || opt == "-i" {
					xargsReplace = "{}"
					idx++
					continue
				}
				if strings.HasPrefix(opt, "--replace=") {
					xargsReplace = strings.TrimPrefix(opt, "--replace=")
					if xargsReplace == "" {
						xargsReplace = "{}"
					}
					idx++
					continue
				}
				if (opt == "-J" || opt == "-R" || opt == "-n" || opt == "-L" || opt == "-d" || opt == "-E" || opt == "-P" || opt == "-s" || opt == "-S" || opt == "-a" ||
					opt == "--max-args" || opt == "--max-lines" || opt == "--max-chars" || opt == "--delimiter" || opt == "--max-procs" || opt == "--arg-file" || opt == "--process-slot-var") && idx+1 < len(tokens) {
					idx += 2
					continue
				}
				idx++
			}
			continue
		}
		break
	}
	if idx >= len(tokens) {
		return Segment{}, nil, viaXargs, xargsReplace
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
	case "eval":
		evalArgs := args
		if len(evalArgs) > 0 && evalArgs[0] == "--" {
			evalArgs = evalArgs[1:]
		}
		if len(evalArgs) > 0 {
			nested = append(nested, strings.Join(evalArgs, " "))
		}
	case "find":
		nested = append(nested, extractFindExecCommands(args)...)
	case "start-process", "saps":
		if sub := extractStartProcessCommand(args); sub != "" {
			nested = append(nested, sub)
		}
	}
	return Segment{Program: prog, Args: args}, nested, viaXargs, xargsReplace
}

func isEnvAssignName(tok string) bool {
	if tok == "" {
		return false
	}
	for i := 0; i < len(tok); i++ {
		if !isIdentByte(tok[i]) {
			return false
		}
	}
	return true
}
