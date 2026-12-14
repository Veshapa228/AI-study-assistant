// A tiny parser for the functions drawn in concept diagrams (ADR 0013), such as "2*sin(x)^2".
// It never uses eval or new Function: the Content-Security-Policy blocks them, and the
// expression comes from the AI. Anything outside this grammar is refused.
//
//   expression := term (("+" | "-") term)*
//   term       := unary (("*" | "/") unary | unary)*      a bare "2x" means 2 * x
//   unary      := ("-" | "+") unary | power
//   power      := primary ("^" unary)?                     right-associative; -x^2 = -(x^2)
//   primary    := number | "x" | "pi" | "e" | function "(" expression ")" | "(" expression ")"

const FUNCTIONS = {
  sin: Math.sin,
  cos: Math.cos,
  tan: Math.tan,
  exp: Math.exp,
  ln: Math.log,
  log: Math.log10,
  sqrt: Math.sqrt,
  abs: Math.abs,
};
const CONSTANTS = { pi: Math.PI, e: Math.E };
const TOKEN = /\s*(?:([a-z]+)|(\d+(?:\.\d+)?|\.\d+)|([x+\-*/^()]))/y;
const MAX_LENGTH = 100;

function tokenize(source) {
  const tokens = [];
  TOKEN.lastIndex = 0;
  while (TOKEN.lastIndex < source.length) {
    const start = TOKEN.lastIndex;
    const match = TOKEN.exec(source);
    if (!match) {
      if (/^\s*$/.test(source.slice(start))) break;
      throw new Error('Unsupported character');
    }
    const [, word, number, symbol] = match;
    if (number !== undefined) tokens.push({ type: 'number', value: Number(number) });
    else if (word !== undefined) {
      // "x" can be glued to a function name by the regex ("xsin"), so split known words.
      for (const part of splitWord(word)) tokens.push({ type: 'word', value: part });
    } else tokens.push({ type: 'symbol', value: symbol });
  }
  return tokens;
}

function splitWord(word) {
  const names = ['sqrt', 'sin', 'cos', 'tan', 'exp', 'abs', 'log', 'ln', 'pi', 'e', 'x'];
  const parts = [];
  let rest = word;
  while (rest) {
    const name = names.find((candidate) => rest.startsWith(candidate));
    if (!name) throw new Error(`Unknown name "${word}"`);
    parts.push(name);
    rest = rest.slice(name.length);
  }
  return parts;
}

/**
 * Turn an expression in x into a function. Throws on anything it does not understand.
 * @param {string} source
 * @returns {(x: number) => number}
 */
export function compileExpression(source) {
  const text = String(source ?? '').toLowerCase();
  if (!text.trim() || text.length > MAX_LENGTH) throw new Error('Empty or too long');
  const tokens = tokenize(text);
  let index = 0;

  const peek = () => tokens[index];
  const isSymbol = (value) => peek()?.type === 'symbol' && peek().value === value;
  const expect = (value) => {
    if (!isSymbol(value)) throw new Error(`Expected "${value}"`);
    index += 1;
  };
  const startsPrimary = () => {
    const token = peek();
    return token && (token.type !== 'symbol' || token.value === '(' || token.value === 'x');
  };

  function expression() {
    let node = term();
    while (isSymbol('+') || isSymbol('-')) {
      const op = peek().value;
      index += 1;
      const left = node;
      const right = term();
      node = op === '+' ? (x) => left(x) + right(x) : (x) => left(x) - right(x);
    }
    return node;
  }

  function term() {
    let node = unary();
    for (;;) {
      if (isSymbol('*') || isSymbol('/')) {
        const op = peek().value;
        index += 1;
        const left = node;
        const right = unary();
        node = op === '*' ? (x) => left(x) * right(x) : (x) => left(x) / right(x);
      } else if (startsPrimary()) {
        const left = node;
        const right = power();
        node = (x) => left(x) * right(x);
      } else {
        return node;
      }
    }
  }

  function unary() {
    if (isSymbol('-')) {
      index += 1;
      const inner = unary();
      return (x) => -inner(x);
    }
    if (isSymbol('+')) {
      index += 1;
      return unary();
    }
    return power();
  }

  function power() {
    const base = primary();
    if (!isSymbol('^')) return base;
    index += 1;
    const exponent = unary();
    return (x) => base(x) ** exponent(x);
  }

  function primary() {
    const token = peek();
    if (!token) throw new Error('Unexpected end');
    index += 1;
    if (token.type === 'number') return () => token.value;
    if (token.type === 'symbol') {
      if (token.value === 'x') return (x) => x;
      if (token.value === '(') {
        const inner = expression();
        expect(')');
        return inner;
      }
      throw new Error(`Unexpected "${token.value}"`);
    }
    if (token.value === 'x') return (x) => x;
    if (Object.hasOwn(CONSTANTS, token.value)) return () => CONSTANTS[token.value];
    if (Object.hasOwn(FUNCTIONS, token.value)) {
      const fn = FUNCTIONS[token.value];
      expect('(');
      const argument = expression();
      expect(')');
      return (x) => fn(argument(x));
    }
    throw new Error(`Unknown name "${token.value}"`);
  }

  const compiled = expression();
  if (index !== tokens.length) throw new Error('Unexpected text after the expression');
  return compiled;
}

/**
 * Sample a function over [low, high]. Points where it is undefined or explodes are null, so
 * the plot can break the line there (for example tan(x) or 1/x).
 * @param {(x: number) => number} fn
 * @param {[number, number]} domain
 * @param {number} [count]
 * @returns {Array<{x: number, y: number | null}>}
 */
export function samplePoints(fn, [low, high], count = 120) {
  const points = [];
  for (let step = 0; step <= count; step += 1) {
    const x = low + ((high - low) * step) / count;
    const y = fn(x);
    points.push({ x, y: Number.isFinite(y) && Math.abs(y) < 1e6 ? y : null });
  }
  return points;
}
