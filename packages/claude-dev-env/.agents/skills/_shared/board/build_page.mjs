import { readFileSync, realpathSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const sharedPath = name => fileURLToPath(new URL(name, import.meta.url));

const KIT_PATH = sharedPath('./kit.css');
const FRAME_PATH = sharedPath('./frame.css');
export const WORDS_PATH = sharedPath('./words.js');
export const SHELL_PATH = sharedPath('./board.html');
export const VIEW_PATH = sharedPath('./board_view.js');
const VIEW_STYLE_PATH = sharedPath('./board_view.css');

const SLOT_PATTERN = /(<(script|style)\b[^>]*\bid="([\w-]+)"[^>]*>)[\s\S]*?(<\/\2>)/g;
const TITLE_SLOT = /<title>[\s\S]*?<\/title>/;

export const readSource = path => readFileSync(path, 'utf8').trimEnd();
export const { escapeHtml } = new Function(`${readSource(WORDS_PATH)}\nreturn BoardWords;`)();
export const scriptSafeJson = value => JSON.stringify(value, null, 2).replace(/</g, '\\u003c');

export function fillPage(page_source, { title, slots }) {
    const all_slots = { 'page-kit': `${readSource(KIT_PATH)}\n${readSource(FRAME_PATH)}`, 'board-words': readSource(WORDS_PATH), ...slots };
    const all_filled = [];
    for (const [id, text] of Object.entries(all_slots)) {
        if (/<\/(script|style)/i.test(text)) throw new Error(`the text for ${id} must not contain a closing tag`);
    }
    const page_html = page_source.replace(SLOT_PATTERN, (whole, opening, tag, id, closing) => {
        if (!Object.hasOwn(all_slots, id)) return whole;
        all_filled.push(id);
        return `${opening}\n${all_slots[id]}\n${closing}`;
    });
    for (const id of Object.keys(all_slots)) {
        if (all_filled.filter(each => each === id).length !== 1) throw new Error(`the page must hold exactly one slot with the id ${id}`);
    }
    return title === undefined ? page_html : page_html.replace(TITLE_SLOT, () => `<title>${escapeHtml(title)}</title>`);
}

export function buildBoard({ title, state = null, corePaths, pagePath, stylePaths = [], metas = {} }) {
    const meta_tags = Object.entries(metas).map(([name, content]) => `<meta name="${name}" content="${escapeHtml(content)}">\n`).join('');
    return fillPage(`${readSource(SHELL_PATH)}\n`.replace('</title>\n', whole => whole + meta_tags), {
        title,
        slots: {
            'board-style': [VIEW_STYLE_PATH, ...stylePaths].map(readSource).join('\n'),
            'board-state': scriptSafeJson(state),
            'board-view': readSource(VIEW_PATH),
            'board-core': corePaths.map(readSource).join('\n'),
            'board-page': readSource(pagePath),
        },
    });
}

function optionsFrom(all_raw) {
    const options = {};
    for (let index = 0; index < all_raw.length; index += 2) {
        if (!all_raw[index].startsWith('--') || all_raw[index + 1] === undefined) throw new Error(`expected --name value, got "${all_raw[index]}"`);
        options[all_raw[index].slice(2)] = all_raw[index + 1];
    }
    return options;
}

export function runWhenMain(module_url, buildPage, usage) {
    if (!process.argv[1] || realpathSync(process.argv[1]) !== realpathSync(fileURLToPath(module_url))) return;
    try {
        const options = optionsFrom(process.argv.slice(2));
        if (!options.out) throw new Error(`usage: ${usage}`);
        const state = options.state ? JSON.parse(readFileSync(options.state, 'utf8')) : null;
        writeFileSync(options.out, buildPage({ title: options.title, state }));
        process.stdout.write(`${options.out}\n`);
    } catch (error) {
        process.stderr.write(`${error.message}\n`);
        process.exitCode = 1;
    }
}
