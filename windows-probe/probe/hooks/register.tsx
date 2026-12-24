import type { Register } from 'claude-code'
export const register: Register = on => {
  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const { Box, Button, Text } = $.ui.resolve(e)
    const mark = <Text color="success">✓</Text>
    const go = () => {}
    const A = () => <Box width={20} height={0.3}><Box flexGrow={3} backgroundColor="success" /><Box flexGrow={1} backgroundColor="promptBorder" /></Box>
    const B = () => <Box width={20} height={0.3} backgroundColor="promptBorder"><Box width="60%" height={0.3} backgroundColor="success" /></Box>
    return (
      <Box flexDirection="column">
        <Box gap={1}>
          <Button key="one" onPress={go}><Text color="success">✓ one</Text></Button>
          <Button key="two" onPress={go}>{mark}<Text> two</Text></Button>
          <Button key="nest" onPress={go}><Text>{mark} nest</Text></Button>
          <Button key="lt" label="labelled" onPress={go}>{mark}<Text> labelled two</Text></Button>
          <Button key="box" onPress={go}><Box>{mark}<Text> boxed</Text></Box></Button>
        </Box>
        <Box gap={1}>
          <Button key="p1" plain onPress={go}><Text color="success">✓ plain one</Text></Button>
          <Button key="p2" plain onPress={go}>{mark}<Text> plain two</Text></Button>
          <Button key="d2" dimColor onPress={go}>{mark}<Text> dim two</Text></Button>
          <Button key="dd" onPress={go}>{mark}<Text dimColor> dim words</Text></Button>
          <Text>{mark} text nest</Text>
        </Box>
        <Text>A plain</Text>{A()}
        <Text>B plain</Text>{B()}
        <Button key="ba" onPress={go}><Box flexDirection="column">{A()}<Text>A words</Text></Box></Button>
        <Button key="bb" onPress={go}><Box flexDirection="column">{B()}<Text>B words</Text></Box></Button>
      </Box>
    )
  })
}
