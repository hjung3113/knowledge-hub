// Interpret a bounded subset of pinned TypeScript syntax. The compiler binds
// identifiers and parses offsets; this collector never emits or runs source code.
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const ts = require('../../apps/docs/node_modules/typescript/lib/typescript.js');
const DATA = Symbol('runtime data');
const OPAQUE = Symbol('unresolved value');
const DB = Symbol('Drizzle database or transaction');
const FASTIFY = Symbol('Fastify instance');
const TRUTHY_DATA = Symbol('truthy runtime data');
const FALSY_DATA = Symbol('falsy runtime data');
const isRuntime = (value) => value === DATA || value === TRUTHY_DATA || value === FALSY_DATA;
const SERVER = 'apps/platform-api/src/server.ts';
const ENTRY = 'apps/platform-api/src/index.ts';
const METHODS = new Set(['get', 'post', 'put', 'patch', 'delete', 'head', 'options', 'route']);
const ARRAY_CALLBACKS = new Set(['map', 'flatMap', 'forEach', 'filter', 'some', 'every', 'find']);
const SELECT = new Set(['select', 'selectDistinct', 'selectDistinctOn']);
const WRITES = new Set(['insert', 'update', 'delete']);
const JOINS = new Set(['innerJoin', 'leftJoin', 'rightJoin', 'fullJoin', 'crossJoin']);
const QUERY_MODIFIERS = new Set([
  'where', 'having', 'groupBy', 'orderBy', 'limit', 'offset', 'for', 'returning',
  'onConflictDoNothing', 'onConflictDoUpdate', '$dynamic',
]);
const PROMISE_CONSUMERS = new Set(['all', 'allSettled', 'race', 'any']);
const MENU_PORTS = new Set(['/api/v1/menu-query', '/api/v1/menu-action']);
const alternatives = (value) => value?.choice ?? [value];
const truth = (value) => {
  if (value?.choice) {
    const outcomes = new Set(value.choice.map(truth));
    if (outcomes.size === 1) return outcomes.values().next().value;
    return outcomes.has(OPAQUE) ? OPAQUE : DATA;
  }
  if (value === DATA || value === OPAQUE) return value;
  return value !== FALSY_DATA && Boolean(value);
};
const choice = (values) => {
  const unique = [...new Set(values.flatMap(alternatives))];
  return unique.length === 1 ? unique[0] : unique.length ? { choice: unique } : OPAQUE;
};
const nameOf = (node) => node && (ts.isIdentifier(node) || ts.isStringLiteralLike(node)
  || ts.isNumericLiteral(node)) ? node.text : undefined;

function location(node, start = node.getStart(node.getSourceFile())) {
  const file = node.getSourceFile();
  return {
    path: file.fileName,
    line: file.getLineAndCharacterOfPosition(start).line + 1,
    end_line: file.getLineAndCharacterOfPosition(node.end - 1).line + 1,
  };
}

function unwrapped(node) {
  while (node && (ts.isParenthesizedExpression(node) || ts.isAsExpression(node)
    || ts.isTypeAssertionExpression(node) || ts.isSatisfiesExpression(node)
    || ts.isNonNullExpression(node))) node = node.expression;
  return node;
}

function writeTarget(node) {
  if (ts.isBinaryExpression(node) && node.operatorToken.kind >= ts.SyntaxKind.FirstAssignment
    && node.operatorToken.kind <= ts.SyntaxKind.LastAssignment) return node.left;
  if (ts.isDeleteExpression(node)) return node.expression;
  if ((ts.isPrefixUnaryExpression(node) || ts.isPostfixUnaryExpression(node))
    && [ts.SyntaxKind.PlusPlusToken, ts.SyntaxKind.MinusMinusToken].includes(node.operator)) return node.operand;
  return undefined;
}

function bindingRoot(target) {
  let node = unwrapped(target);
  while (ts.isPropertyAccessExpression(node) || ts.isElementAccessExpression(node)) node = unwrapped(node.expression);
  return ts.isIdentifier(node) ? node : undefined;
}

function relative(file, specifier) {
  return specifier.startsWith('.')
    ? path.posix.normalize(path.posix.join(path.posix.dirname(file), specifier.replace(/\.js$/, '')))
    : undefined;
}

class Bindings {
  constructor(files, tables) {
    this.files = new Map(Object.entries(files).map(([file, raw]) =>
      [file, ts.createSourceFile(file, raw, ts.ScriptTarget.Latest, true)]));
    this.tables = new Map(tables.map(([file, name, key]) => [file + ':' + name, { table: key }]));
    const program = ts.createProgram([...this.files.keys()], { noLib: true, noResolve: true }, {
      getSourceFile: (file) => this.files.get(file),
      fileExists: (file) => this.files.has(file),
      readFile: (file) => files[file],
      getCurrentDirectory: () => '',
      getDefaultLibFileName: () => '',
      getCanonicalFileName: (file) => file,
      getNewLine: () => '\n',
      useCaseSensitiveFileNames: () => true,
    });
    this.checker = program.getTypeChecker();
    this.registrations = new Map();
    this.mountCalls = new Map();
    this.writes = new Map();
    for (const [file, source] of this.files) {
      const registrations = [];
      const visit = (node, owner) => {
        if (ts.isFunctionLike(node)) owner = node;
        if (ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression)) {
          const method = node.expression.name.text;
          if (METHODS.has(method)) registrations.push(node);
          if (owner && method === 'register') {
            if (!this.mountCalls.has(owner)) this.mountCalls.set(owner, []);
            this.mountCalls.get(owner).push(node);
          }
        }
        const target = writeTarget(node);
        if (target) {
          const root = bindingRoot(target);
          if (root) {
            const symbol = this.symbol(root);
            if (!this.writes.has(symbol)) this.writes.set(symbol, []);
            this.writes.get(symbol).push({ node, owner });
          }
        }
        ts.forEachChild(node, (child) => visit(child, owner));
      };
      visit(source, undefined);
      this.registrations.set(file, registrations);
    }
  }

  symbol(node) {
    return ts.isShorthandPropertyAssignment(node.parent)
      ? this.checker.getShorthandAssignmentValueSymbol(node.parent)
      : this.checker.getSymbolAtLocation(node);
  }

  target(source, specifier) {
    const base = relative(source.fileName, specifier);
    if (!base) return undefined;
    return [base, base + '.ts', base + '/index.ts'].find((file) => this.files.has(file)) ?? base + '.ts';
  }

  exported(file, name, seen = new Set()) {
    if (this.tables.has(file + ':' + name)) return this.tables.get(file + ':' + name);
    if (seen.has(file)) return undefined;
    const source = this.files.get(file);
    if (!source) return undefined;
    const next = new Set([...seen, file]);
    for (const statement of source.statements) {
      if (!ts.isExportDeclaration(statement)) continue;
      const target = statement.moduleSpecifier && this.target(source, statement.moduleSpecifier.text);
      if (statement.exportClause && ts.isNamedExports(statement.exportClause)) {
        const match = statement.exportClause.elements.find((entry) => entry.name.text === name);
        if (match && !match.isTypeOnly) {
          return target ? this.exported(target, (match.propertyName ?? match.name).text, next)
            : this.checker.getExportSpecifierLocalTargetSymbol(match)?.declarations?.[0];
        }
      } else if (target && !statement.exportClause) {
        const result = this.exported(target, name, next);
        if (result) return result;
      }
    }
    const module = this.checker.getSymbolAtLocation(source);
    return module && this.checker.getExportsOfModule(module).find((symbol) => symbol.name === name)
      ?.declarations?.[0];
  }
}

class RouteTrace {
  constructor(bindings) {
    this.bindings = bindings;
    this.operations = new Map();
    this.limits = new Set();
    this.active = new Set();
    this.invalidBindings = new Set();
    this.invalidObjects = new WeakSet();
    this.remaining = 16000;
  }

  limit(reason) {
    this.limits.add(reason);
    return OPAQUE;
  }

  step() {
    if (--this.remaining >= 0) return true;
    this.limit('analysis_budget');
    return false;
  }

  record(source, context, operation) {
    if (context.collect === false) return;
    const key = JSON.stringify([source, operation]);
    if (!this.operations.has(key)) this.operations.set(key, { operation: source, chain: context.chain, ...operation });
  }

  member(value, key, context) {
    if (value?.choice) return choice(value.choice.map((item) => this.member(item, key, context)));
    if (value?.module) return this.declaration(this.bindings.exported(value.module, key), context);
    if (value?.fields?.has(key)) {
      const result = value.fields.get(key);
      if (value.origin?.length && (result?.fn || result?.fields)) {
        return { ...result, origin: [...value.origin, ...(result.origin ?? [])] };
      }
      return result;
    }

    if (Array.isArray(value)) {
      if (!this.invalidObjects.has(value)) return value[key];
      return key === 'length' ? DATA : OPAQUE;
    }
    if (value === undefined || value === null) return undefined;
    if (value?.fields) return this.invalidObjects.has(value.fields) ? OPAQUE : value.open ? DATA : undefined;
    return value === OPAQUE ? OPAQUE : DATA;
  }

  imported(declaration) {
    const clause = ts.isImportSpecifier(declaration) ? declaration.parent.parent
      : ts.isImportClause(declaration) ? declaration : declaration.parent;
    const specifier = clause.parent.moduleSpecifier.text;
    const module = this.bindings.target(declaration.getSourceFile(), specifier);
    return { specifier, module };
  }

  declaration(declaration, context) {
    if (!declaration) return OPAQUE;
    if (declaration.table) return declaration;
    if (ts.isImportSpecifier(declaration) || ts.isNamespaceImport(declaration) || ts.isImportClause(declaration)) {
      const clause = ts.isImportSpecifier(declaration) ? declaration.parent.parent
        : ts.isImportClause(declaration) ? declaration : declaration.parent;
      if (declaration.isTypeOnly || clause.isTypeOnly) return OPAQUE;
      const { specifier, module } = this.imported(declaration);
      const name = ts.isImportClause(declaration) ? 'default' : (declaration.propertyName ?? declaration.name).text;
      if (!module) {
        if (specifier === 'drizzle-orm' && (name === 'sql' || name === 'alias')) return { intrinsic: name };
        if (specifier === 'fastify' && ['default', 'fastify'].includes(name)) return { intrinsic: 'fastify' };
        if (specifier === 'drizzle-orm/node-postgres' && name === 'drizzle') return { intrinsic: 'drizzle' };
        if (specifier === 'drizzle-orm/pg-core' && name === 'pgSchema') return { intrinsic: 'pgSchema' };
        return DATA;
      }
      return ts.isNamespaceImport(declaration) ? { module }
        : this.declaration(this.bindings.exported(module, name), { ...context, env: new Map() });
    }
    if (ts.isFunctionDeclaration(declaration) && declaration.body) {
      return { fn: declaration, env: context.env };
    }
    if (ts.isVariableDeclaration(declaration) && declaration.initializer
      && declaration.parent.flags & ts.NodeFlags.Const) {
      return this.value(declaration.initializer, context);
    }
    if (ts.isBindingElement(declaration) && (ts.isParameter(declaration.parent.parent)
      || ts.isVariableDeclaration(declaration.parent.parent))) {
      return this.bindingValue(declaration, this.declaration(declaration.parent.parent, context), context);
    }
    if (ts.isParameter(declaration)) return OPAQUE;
    return DATA;
  }

  serverOptions(root, context) {
    const entry = this.bindings.files.get(ENTRY);
    const calls = [];
    for (const statement of entry?.statements ?? []) {
      if (!ts.isVariableStatement(statement)) continue;
      for (const { initializer } of statement.declarationList.declarations) {
        if (!initializer) continue;
        const node = unwrapped(ts.isAwaitExpression(initializer) ? initializer.expression : initializer);
        if (ts.isCallExpression(node) && ts.isIdentifier(node.expression)
          && this.value(node.expression, context)?.fn === root) calls.push(node);
      }
    }
    return calls.length === 1 ? this.value(calls[0].arguments[0], context) : OPAQUE;
  }

  bindingValue(element, value, context) {
    if (element.dotDotDotToken) return DATA;
    const pattern = element.parent;
    const key = ts.isArrayBindingPattern(pattern) ? pattern.elements.indexOf(element)
      : nameOf(element.propertyName ?? element.name);
    const member = this.member(value, key, context);
    return member === undefined && element.initializer ? this.value(element.initializer, context) : member;
  }

  bind(pattern, value, context) {
    if (ts.isIdentifier(pattern)) {
      context.env.set(this.bindings.symbol(pattern), value);
    } else {
      for (const element of pattern.elements) {
        if (ts.isBindingElement(element)) this.bind(element.name, this.bindingValue(element, value, context), context);
      }
    }
  }

  identifier(node, context) {
    const symbol = this.bindings.symbol(node);
    if (symbol && this.invalidBindings.has(symbol)) return OPAQUE;
    if (context.env.has(symbol)) return context.env.get(symbol);
    if (node.text === 'undefined' && !symbol?.declarations?.length) return undefined;
    if (!symbol) return DATA;
    if (this.active.has(symbol)) return OPAQUE;
    this.active.add(symbol);
    try {
      const declaration = symbol.valueDeclaration ?? symbol.declarations?.[0];
      if (context.collect === false && this.bindings.writes.get(symbol)?.some(({ node: write, owner }) =>
        write.getSourceFile() === node.getSourceFile()
        && write.pos < (context.setupPoint?.getSourceFile() === node.getSourceFile() ? context.setupPoint.pos : node.pos)
        && (!owner || owner.pos <= node.pos && node.end <= owner.end))) return OPAQUE;
      if (declaration && ts.isVariableDeclaration(declaration) && declaration.getSourceFile() === node.getSourceFile()
        && declaration.pos > node.pos) return OPAQUE;
      return this.declaration(declaration, { ...context, collect: false });
    } finally {
      this.active.delete(symbol);
    }
  }

  value(expression, context) {
    const node = unwrapped(expression);
    if (!node || !this.step()) return OPAQUE;
    if (ts.isAwaitExpression(node)) return this.consume(this.value(node.expression, context), context);
    if (ts.isIdentifier(node)) return this.identifier(node, context);
    if (ts.isStringLiteralLike(node)) return node.text;
    if (ts.isNumericLiteral(node)) return Number(node.text);
    if (node.kind === ts.SyntaxKind.TrueKeyword) return true;
    if (node.kind === ts.SyntaxKind.FalseKeyword) return false;
    if (node.kind === ts.SyntaxKind.NullKeyword) return null;
    if (ts.isArrowFunction(node) || ts.isFunctionExpression(node)) return { fn: node, env: context.env };
    if (ts.isArrayLiteralExpression(node)) {
      if (node.elements.some(ts.isSpreadElement)) return OPAQUE;
      return node.elements.map((item) => this.value(item, context));
    }
    if (ts.isObjectLiteralExpression(node)) return this.object(node, context);
    if (ts.isPropertyAccessExpression(node) || ts.isElementAccessExpression(node)) {
      const key = ts.isPropertyAccessExpression(node) ? node.name.text : this.value(node.argumentExpression, context);
      return typeof key === 'string' || typeof key === 'number'
        ? this.member(this.value(node.expression, context), key, context) : OPAQUE;
    }
    if (ts.isCallExpression(node)) return this.call(node, context);
    if (ts.isTaggedTemplateExpression(node)) return this.sql(node, context);
    if (ts.isConditionalExpression(node)) {
      const test = truth(this.value(node.condition, context));
      if (test === OPAQUE) {
        this.unresolvedWrites(node.whenTrue, context);
        this.unresolvedWrites(node.whenFalse, context);
        return this.limit('unresolved_branch');
      }
      if (test === DATA) {
        const left = this.fork(context);
        const right = this.fork(context);
        const result = choice([this.value(node.whenTrue, left), this.value(node.whenFalse, right)]);
        this.merge(context, [left, right]);
        return result;
      }
      return this.value(test ? node.whenTrue : node.whenFalse, context);
    }
    if (ts.isPrefixUnaryExpression(node) && node.operator === ts.SyntaxKind.ExclamationToken) {
      return choice(alternatives(this.value(node.operand, context)).map((value) => {
        const test = truth(value);
        return typeof test === 'boolean' ? !test : test;
      }));
    }
    if (ts.isBinaryExpression(node)) return this.binary(node, context);
    if (ts.isDeleteExpression(node) || ts.isPostfixUnaryExpression(node)
      || ts.isPrefixUnaryExpression(node) && [ts.SyntaxKind.PlusPlusToken, ts.SyntaxKind.MinusMinusToken].includes(node.operator)) {
      this.assign(ts.isDeleteExpression(node) ? node.expression : node.operand, OPAQUE, context);
      return this.limit('unsupported_effect');
    }
    if (ts.isNewExpression(node)) {
      for (const arg of node.arguments ?? []) this.value(arg, context);
      return DATA;
    }
    if (ts.isTemplateExpression(node)) {
      const values = node.templateSpans.map((span) => this.value(span.expression, context));
      if (values.some((value) => value === DATA || value === OPAQUE || value != null
        && !['string', 'number', 'boolean', 'bigint'].includes(typeof value))) return OPAQUE;
      return node.templateSpans.reduce((text, span, index) => text + String(values[index]) + span.literal.text,
        node.head.text);
    }
    return DATA;
  }

  object(node, context) {
    const fields = new Map();
    let open = false;
    for (const property of node.properties) {
      if (ts.isSpreadAssignment(property)) {
        const value = this.value(property.expression, context);
        const variants = alternatives(value);
        const known = variants.every((item) => item?.fields && !item.open
          || item === null || item === undefined || item === false);
        if (known) {
          const keys = new Set(variants.flatMap((item) => [...(item?.fields?.keys() ?? [])]));
          for (const key of keys) {
            fields.set(key, choice(variants.map((item) =>
              item?.fields?.has(key) ? this.member(item, key, context) : fields.get(key))));
          }
        } else {
          // Conditional spreads with fixed keys cannot overwrite other fields.
          const expression = unwrapped(property.expression);
          if (ts.isConditionalExpression(expression)) {
            const objects = [expression.whenTrue, expression.whenFalse].map(unwrapped);
            if (objects.every((item) => ts.isObjectLiteralExpression(item)
              && item.properties.every((entry) => nameOf(entry.name) !== undefined))) {
              for (const item of objects) {
                for (const entry of item.properties) fields.set(nameOf(entry.name), OPAQUE);
              }
              continue;
            }
          }
          // An opaque spread can overwrite earlier properties.
          for (const key of fields.keys()) fields.set(key, OPAQUE);
          open = true;
        }
      } else {
        const key = nameOf(property.name);
        if (key === undefined) {
          for (const name of fields.keys()) fields.set(name, OPAQUE);
          open = true;
        } else if (ts.isMethodDeclaration(property)) {
          fields.set(key, { fn: property, env: context.env });
        } else if (ts.isShorthandPropertyAssignment(property)) {
          fields.set(key, this.value(property.name, context));
        } else if (ts.isPropertyAssignment(property)) {
          fields.set(key, this.value(property.initializer, context));
        }
      }
    }
    return { fields, open };
  }

  fork(context) {
    return { ...context, env: new Map(context.env), speculative: true };
  }

  merge(context, branches) {
    const keys = new Set(branches.flatMap(({ env }) => [...env.keys()]));
    for (const key of keys) {
      const values = branches.map(({ env }) => env.has(key) ? env.get(key) : context.env.get(key));
      context.env.set(key, values.every((value) => value === values[0]) ? values[0] : OPAQUE);
    }
  }

  invalidate(value, seen = new Set()) {
    for (const item of alternatives(value)) {
      if (!item?.fields || seen.has(item.fields)) continue;
      seen.add(item.fields);
      for (const [key, field] of item.fields) {
        this.invalidate(field, seen);
        item.fields.set(key, OPAQUE);
      }
      this.invalidObjects.add(item.fields);
    }
  }

  unresolvedWrites(node, context) {
    // Inspect targets without executing a skipped expression or callback.
    const mark = (target) => {
      const value = unwrapped(target);
      if (ts.isIdentifier(value)) this.invalidBindings.add(this.bindings.symbol(value));
      else if (ts.isPropertyAccessExpression(value) || ts.isElementAccessExpression(value)) {
        const root = bindingRoot(value);
        if (root) {
          const symbol = this.bindings.symbol(root);
          const object = context.env.get(symbol);
          if (Array.isArray(object)) this.invalidObjects.add(object);
          else if (object?.fields) this.invalidate(object);
          else this.invalidBindings.add(symbol);
        }
      } else ts.forEachChild(value, mark);
    };
    const visit = (part) => {
      const target = writeTarget(part);
      if (target) mark(target);
      // A call skipped with the surrounding statement can still mutate the
      // receiver. The array is no longer the concrete value seen so far.
      const called = ts.isCallExpression(part) ? unwrapped(part.expression) : undefined;
      if (called && ts.isPropertyAccessExpression(called)
        && ['push', 'pop', 'shift', 'unshift', 'splice', 'sort', 'reverse', 'fill', 'copyWithin']
          .includes(called.name.text)) {
        const root = bindingRoot(called.expression);
        const object = root && context.env.get(this.bindings.symbol(root));
        if (Array.isArray(object)) this.invalidObjects.add(object);
      }
      ts.forEachChild(part, visit);
    };
    visit(node);
  }

  assign(target, value, context) {
    const node = unwrapped(target);
    if (ts.isIdentifier(node)) {
      const symbol = this.bindings.symbol(node);
      if (!symbol) return this.limit('unsupported_effect');
      context.env.set(symbol, value);
      if (context.closure?.has(symbol)) this.invalidBindings.add(symbol);
      return value;
    }
    if (ts.isPropertyAccessExpression(node) || ts.isElementAccessExpression(node)) {
      const root = bindingRoot(node);
      const symbol = root && this.bindings.symbol(root);
      const receiver = this.value(node.expression, context);
      const key = ts.isPropertyAccessExpression(node) ? node.name.text : this.value(node.argumentExpression, context);
      if (symbol && !context.env.has(symbol)) this.invalidBindings.add(symbol);
      if (Array.isArray(receiver)) {
        if (!context.speculative && Number.isInteger(key) && key >= 0 && key < receiver.length) {
          receiver[key] = value;
          return value;
        }
        this.invalidObjects.add(receiver);
      }
      if (receiver?.fields && ['string', 'number'].includes(typeof key)) {
        receiver.fields.set(key, context.speculative ? OPAQUE : value);
        return value;
      }
      this.invalidate(receiver);
    } else {
      // A destructuring write can change any identifier in its target.
      const invalidate = (part) => {
        if (ts.isIdentifier(part)) this.assign(part, OPAQUE, context);
        else if (ts.isPropertyAccessExpression(part) || ts.isElementAccessExpression(part)) {
          this.assign(part, OPAQUE, context);
        } else ts.forEachChild(part, invalidate);
      };
      invalidate(node);
    }
    return this.limit('unsupported_effect');
  }

  binary(node, context) {
    const op = node.operatorToken.kind;
    if (op >= ts.SyntaxKind.FirstAssignment && op <= ts.SyntaxKind.LastAssignment) {
      if (op === ts.SyntaxKind.EqualsToken) return this.assign(node.left, this.value(node.right, context), context);
      this.assign(node.left, OPAQUE, context);
      this.unresolvedWrites(node.right, context);
      return this.limit('unsupported_effect');
    }
    const left = this.value(node.left, context);
    if ([ts.SyntaxKind.AmpersandAmpersandToken, ts.SyntaxKind.BarBarToken, ts.SyntaxKind.QuestionQuestionToken].includes(op)) {
      const nullish = op === ts.SyntaxKind.QuestionQuestionToken;
      const items = alternatives(left);
      const tests = items.map((item) => {
        if (item === OPAQUE || item === DATA) return item;
        return nullish ? item == null : truth(item) === (op === ts.SyntaxKind.AmpersandAmpersandToken);
      });
      // One unresolved alternative must not erase a proven boolean. It also
      // must not open a side that no proven alternative selects.
      const proven = tests.flatMap((test, index) => test === OPAQUE ? [] : [[test, items[index]]]);
      if (!proven.length) {
        if (nullish) {
          // The fallback can run when the left side is nullish, but an
          // unresolved left side does not prove that. Keep the fallback's
          // writes, record none of its queries, and return an unknown value.
          this.evaluateUnproven(node.right, context);
          return DATA;
        }
        this.unresolvedWrites(node.right, context);
        return this.limit('unresolved_branch');
      }
      if (proven.length !== tests.length) this.limits.add('unresolved_branch');
      const provenTests = proven.map(([test]) => test);
      const provenItems = proven.map(([, item]) => item);
      if (provenTests.every((test) => test === true)) return this.value(node.right, context);
      if (provenTests.every((test) => test === false)) return choice(provenItems);
      if (!provenTests.includes(true)) {
        // && / || with a runtime-unknown operand can still select the other
        // side, so that side's query is reachable. ?? only runs for nullish,
        // which an unknown value does not prove.
        if (nullish || !provenTests.some((test) => test === DATA)) {
          this.evaluateUnproven(node.right, context);
          return DATA;
        }
      }
      const right = this.fork(context);
      const result = this.value(node.right, right);
      this.merge(context, [context, right]);
      // Keep only the alternatives for which the left operand is selected.
      const retained = provenItems.flatMap((item, index) => {
        if (provenTests[index] === true) return [];
        if (item !== DATA || nullish) return [item];
        return [op === ts.SyntaxKind.AmpersandAmpersandToken ? FALSY_DATA : TRUTHY_DATA];
      });
      return choice([...retained, result]);
    }
    const right = this.value(node.right, context);
    if (op === ts.SyntaxKind.EqualsEqualsEqualsToken || op === ts.SyntaxKind.ExclamationEqualsEqualsToken) {
      return choice(alternatives(left).flatMap((a) => alternatives(right).map((b) => {
        if (a === OPAQUE || b === OPAQUE) return OPAQUE;
        if (isRuntime(a) || isRuntime(b)) return DATA;
        return (a === b) === (op === ts.SyntaxKind.EqualsEqualsEqualsToken);
      })));
    }
    return [...alternatives(left), ...alternatives(right)].includes(OPAQUE) ? OPAQUE : DATA;
  }

  evaluateUnproven(node, context) {
    const collect = context.collect;
    context.collect = false;
    try {
      return this.value(node, context);
    } finally {
      context.collect = collect;
    }
  }

  consume(value, context) {
    return choice(alternatives(value).map((item) => {
      if (!item?.query || item.prepared) return item;
      if (!item.ready) return this.limit('unresolved_call');
      for (const { source, chain, operation } of item.query) {
        this.record(source, { ...context, chain }, operation);
      }
      return DATA;
    }));
  }

  queryCall(receiver, method, args, node, context) {
    const table = args[0]?.table;
    const locationOfTable = () => ({
      source: location(node, node.expression.name.getStart()),
      chain: context.chain,
      operation: { table },
    });
    if (receiver === DB) {
      if (SELECT.has(method)) return { query: [], kind: 'select', ready: false };
      if (WRITES.has(method) && table) {
        return { query: [locationOfTable()], kind: method, ready: method === 'delete' };
      }
      if (method === 'execute') {
        return choice(alternatives(args[0]).map((arg) => arg?.sql
          ? { query: [{ source: arg.source, chain: context.chain, operation: { sql: arg.sql } }], ready: true }
          : this.limit('unresolved_call')));
      }
      if (method === 'transaction' && args[0]?.fn) {
        return this.consume(this.invoke(args[0], [DB], context), context);
      }
      return this.limit('unresolved_call');
    }
    if (method === 'from' && receiver.kind === 'select' && !receiver.ready && table) {
      return { ...receiver, query: [locationOfTable()], ready: true };
    }
    if (receiver.ready && receiver.kind === 'select' && JOINS.has(method) && (table || args[0]?.sql)) {
      return table ? { ...receiver, query: [...receiver.query, locationOfTable()] } : receiver;
    }
    if (method === 'values' && receiver.kind === 'insert' || method === 'set' && receiver.kind === 'update') {
      return { ...receiver, ready: true };
    }
    if (receiver.ready && method === 'execute') return this.consume({ ...receiver, prepared: false }, context);
    if (receiver.ready && !receiver.prepared) {
      if (method === 'prepare') return { ...receiver, prepared: true };
      if (QUERY_MODIFIERS.has(method)) return receiver;
      if (['then', 'catch', 'finally'].includes(method)) return this.consume(receiver, context);
    }
    return this.limit('unresolved_call');
  }

  call(node, context) {
    const callee = unwrapped(node.expression);
    const receiver = ts.isPropertyAccessExpression(callee) ? this.value(callee.expression, context) : undefined;
    const value = ts.isPropertyAccessExpression(callee) ? this.member(receiver, callee.name.text, context)
      : this.value(callee, context);
    if (node.questionDotToken || callee.questionDotToken) {
      const checked = node.questionDotToken ? value : receiver;
      if (checked == null) return undefined;
      if (checked === OPAQUE || checked?.choice) return this.limit('unresolved_call');
    }
    const args = node.arguments.map((arg) => this.value(arg, context));
    if (value?.intrinsic === 'fastify') return FASTIFY;
    if (value?.intrinsic === 'drizzle') return DB;
    if (value?.intrinsic === 'alias') return args[0]?.table ? args[0] : OPAQUE;
    if (value?.intrinsic === 'pgSchema') return typeof args[0] === 'string' ? { pgSchema: args[0] } : OPAQUE;
    if (value?.fn) return this.invoke(value, args, context);
    if (ts.isPropertyAccessExpression(callee)) {
      const method = callee.name.text;
      if (Array.isArray(receiver) && this.invalidObjects.has(receiver)) {
        // The elements are unknown, not an analysis failure: a later length
        // check must still reach the non-empty query.
        if (['map', 'flatMap', 'filter'].includes(method)) {
          if (args[0]?.fn) this.unresolvedWrites(args[0].fn.body, { env: args[0].env });
          this.limits.add('dynamic_loop');
          return DATA;
        }
        return this.limit('unresolved_call');
      }
      if (receiver === FASTIFY && method === 'withTypeProvider' && !args.length) return FASTIFY;
      if (receiver === DB || receiver?.query) return this.queryCall(receiver, method, args, node, context);
      if (PROMISE_CONSUMERS.has(method) && ts.isIdentifier(callee.expression) && callee.expression.text === 'Promise'
        && !this.bindings.symbol(callee.expression) && Array.isArray(args[0])) {
        for (const item of args[0]) this.consume(item, context);
        return DATA;
      }
      if (receiver?.pgSchema && method === 'view' && typeof args[0] === 'string') {
        return { table: `${receiver.pgSchema}.${args[0]}` };
      }
      // `.with().as()` configures a view; the relation name stays on the symbol.
      if (receiver?.table && (method === 'with' || method === 'as')) return receiver;
      if (receiver?.intrinsic === 'sql' && method === 'join') return this.sqlJoin(args, node);
      if (Array.isArray(receiver) && method === 'push' && !this.invalidObjects.has(receiver)) {
        // Reachable branches share the array. Keeping every pushed fragment
        // records the relations an execution of this statement can read.
        for (const arg of args) receiver.push(arg);
        return receiver.length;
      }
      if (Array.isArray(receiver) && method === 'includes' && args[0] !== DATA && args[0] !== OPAQUE) {
        return receiver.includes(args[0]);
      }
      if (Array.isArray(receiver) && method === 'find' && args[0]?.fn) {
        if (receiver.length > 32) return this.limit('analysis_budget');
        const options = [];
        for (const entry of receiver) {
          const match = truth(this.invoke(args[0], [entry], context));
          if (match === OPAQUE) return this.limit('unresolved_branch');
          if (match === true) return choice([...options, entry]);
          if (match === DATA) options.push(entry);
        }
        return choice([...options, undefined]);
      }
      if (Array.isArray(receiver) && ARRAY_CALLBACKS.has(method)
        && args[0]?.fn) {
        if (receiver.length > 32) return this.limit('analysis_budget');
        const results = [];
        // some/every can short-circuit before reaching later elements.
        for (const [index, item] of receiver.entries()) {
          const result = this.invoke(args[0], [item, index, receiver], context);
          if (method === 'some' || method === 'every') {
            const test = truth(result);
            if (test === OPAQUE) return this.limit('unresolved_branch');
            if (test === (method === 'some')) return test;
          }
          results.push(result);
        }
        if (method === 'map') return results;
        if (method === 'forEach') return undefined;
        if (method === 'filter') {
          const kept = [];
          for (const [index, item] of receiver.entries()) {
            const test = truth(results[index]);
            if (test !== true && test !== false) return DATA;
            if (test) kept.push(item);
          }
          return kept;
        }
        if (method === 'flatMap') {
          const flat = [];
          for (const result of results) {
            if (Array.isArray(result) && !this.invalidObjects.has(result)) flat.push(...result);
            else if (result?.choice || result === DATA || result === OPAQUE) return DATA;
            else flat.push(result);
          }
          return flat;
        }
        return DATA;
      }
      if (value === DATA && ARRAY_CALLBACKS.has(method) && args[0]?.fn) {
        this.unresolvedWrites(args[0].fn.body, { env: args[0].env });
        this.limit('dynamic_loop');
        return DATA;
      }
    }
    if (context.collect !== false) {
      this.invalidate(receiver);
      for (const arg of args) {
        this.invalidate(arg);
        if (arg?.fn?.body) this.unresolvedWrites(arg.fn.body, { env: arg.env });
      }
    }
    if (value === OPAQUE || value === undefined || value?.choice
      || ts.isIdentifier(callee) && !this.bindings.symbol(callee) || args.some((arg) => arg?.fn || arg?.query)
      || ts.isElementAccessExpression(callee)) {
      return this.limit('unresolved_call');
    }
    this.limits.add('unresolved_call');
    return DATA;
  }

  sqlText(value) {
    if (value?.choice) return value.choice.map((item) => this.sqlText(item)).join(' ');
    if (typeof value?.sql === 'string') return value.sql;
    if (typeof value?.table === 'string') return value.table;
    return '__dynamic_value__';
  }

  sqlJoin(args, node) {
    const separator = typeof args[1]?.sql === 'string' ? args[1].sql : '';
    // A predicate can be null on one reachable branch and an array on another.
    // Join every concrete array; a null alternative runs no statement.
    const lists = alternatives(args[0]).filter((item) => Array.isArray(item) && !this.invalidObjects.has(item));
    const sql = lists.length
      ? lists.map((parts) => parts.map((part) => this.sqlText(part)).join(separator)).join(separator)
      : '__dynamic_value__';
    return { sql, source: location(node) };
  }

  sql(node, context) {
    const tag = this.value(node.tag, context);
    if (tag?.intrinsic !== 'sql') return OPAQUE;
    const template = node.template;
    let sql = ts.isTemplateExpression(template) ? template.head.text : template.text;
    for (const span of template.templateSpans ?? []) {
      sql += this.sqlText(this.value(span.expression, context)) + span.literal.text;
    }
    return { sql, source: location(node) };
  }

  invoke(callable, args, caller, entry = false) {
    const { fn, env, origin = [] } = callable;
    if (this.active.has(fn)) return this.limit('recursive_call');
    if (this.active.size > 48) return this.limit('analysis_budget');
    this.active.add(fn);
    try {
      const step = location(fn);
      const chain = entry ? caller.chain : [...caller.chain, ...origin, step];
      const context = { env: new Map(env), closure: env, chain, collect: caller.collect, speculative: caller.speculative };
      fn.parameters.forEach((param, index) => {
        const passed = args[index];
        const value = passed === undefined && param.initializer ? this.value(param.initializer, context)
          : passed;
        this.bind(param.name, value, context);
      });
      if (!fn.body) return OPAQUE;
      const flow = ts.isBlock(fn.body) ? this.block(fn.body.statements, context)
        : { returns: [this.value(fn.body, context)] };
      const returned = choice([...flow.returns, ...(flow.next ? [undefined] : [])]);
      const result = entry || (ts.getCombinedModifierFlags(fn) & ts.ModifierFlags.Async)
        ? this.consume(returned, context) : returned;
      return this.withOrigin(result, step);
    } finally {
      this.active.delete(fn);
    }
  }

  withOrigin(value, step) {
    if (value?.choice) return choice(value.choice.map((item) => this.withOrigin(item, step)));
    if (value?.fn || (value?.fields && [...value.fields.values()].some((item) => item?.fn))) {
      return { ...value, origin: [step, ...(value.origin ?? [])] };
    }
    return value;
  }

  block(statements, context) {
    const returns = [];
    for (const statement of statements) {
      if (!this.step()) return { returns, next: false };
      const flow = this.statement(statement, context);
      returns.push(...flow.returns);
      if (!flow.next) return { returns, next: false };
    }
    return { returns, next: true };
  }

  statement(node, context) {
    if (ts.isBlock(node)) return this.block(node.statements, context);
    if (ts.isReturnStatement(node)) {
      return { returns: [node.expression ? this.value(node.expression, context) : undefined], next: false };
    }
    if (ts.isThrowStatement(node)) {
      this.value(node.expression, context);
      return { returns: [], next: false };
    }
    if (ts.isVariableStatement(node)) {
      for (const declaration of node.declarationList.declarations) {
        const value = declaration.initializer ? this.value(declaration.initializer, context) : DATA;
        this.bind(declaration.name, value, context);
      }
    } else if (ts.isExpressionStatement(node)) {
      this.value(node.expression, context);
    } else if (ts.isIfStatement(node)) {
      return this.branch(node, context);
    } else if (ts.isSwitchStatement(node)) {
      const value = this.value(node.expression, context);
      if (isRuntime(value) || value === OPAQUE || value?.choice) {
        this.limit('unresolved_branch');
        return { returns: [], next: false };
      }
      const clauses = [...node.caseBlock.clauses];
      const labels = clauses.map((clause) => {
        if (ts.isDefaultClause(clause)) return null;
        const expr = unwrapped(clause.expression);
        return ts.isStringLiteralLike(expr) || ts.isNumericLiteral(expr) ? this.value(expr, context) : OPAQUE;
      });
      if (labels.some((label) => label === DATA || label === OPAQUE || label?.choice)) {
        this.limit('unresolved_branch');
        return { returns: [], next: false };
      }
      let start = clauses.findIndex((clause, index) => ts.isCaseClause(clause) && labels[index] === value);
      if (start < 0) start = clauses.findIndex(ts.isDefaultClause);
      const statements = start < 0 ? [] : clauses.slice(start).flatMap((clause) => [...clause.statements]);
      const exit = statements.findIndex(ts.isBreakStatement);
      return this.block(exit < 0 ? statements : statements.slice(0, exit), context);
    } else if (ts.isTryStatement(node)) {
      const body = this.statement(node.tryBlock, context);
      if (node.catchClause) this.limit('exception_handler');
      const finalizer = node.finallyBlock && this.statement(node.finallyBlock, context);
      return finalizer && !finalizer.next ? finalizer : body;
    } else if (ts.isForOfStatement(node) && ts.isVariableDeclarationList(node.initializer)) {
      const list = this.value(node.expression, context);
      if (Array.isArray(list) && !this.invalidObjects.has(list) && list.length <= 32) {
        const returns = [];
        for (const item of list) {
          const child = { ...context, env: new Map(context.env) };
          this.bind(node.initializer.declarations[0].name, item, child);
          const flow = this.statement(node.statement, child);
          returns.push(...flow.returns);
          if (!flow.next) return { returns, next: false };
          this.merge(context, [child]);
        }
        return { returns, next: true };
      }
      this.unresolvedWrites(node.statement, context);
      this.limit('dynamic_loop');
    } else if (!ts.isFunctionDeclaration(node) && !ts.isTypeAliasDeclaration(node)
      && !ts.isInterfaceDeclaration(node) && !ts.isEmptyStatement(node)) {
      this.limit('unsupported_statement');
      return { returns: [], next: false };
    }
    return { returns: [], next: true };
  }

  branch(node, context) {
    const test = this.value(node.expression, context);
    const outcomes = new Set(alternatives(test).map(truth));
    if (outcomes.has(OPAQUE)) {
      this.limit('unresolved_branch');
      outcomes.delete(OPAQUE);
    }
    const returns = [];
    const continuing = [];
    const branches = [];
    for (const [take, branch] of [[true, node.thenStatement], [false, node.elseStatement]]) {
      if (!outcomes.has(take) && !outcomes.has(DATA)) continue;
      const child = this.fork(context);
      child.speculative = context.speculative || outcomes.size > 1 || outcomes.has(DATA);
      const flow = branch ? this.statement(branch, child) : { returns: [], next: true };
      if (flow.next) {
        continuing.push(take);
        branches.push(child);
      }
      returns.push(...flow.returns);
    }
    if (branches.length) this.merge(context, branches);
    if (continuing.length === 1) this.refine(node.expression, context, continuing[0]);
    return { returns, next: continuing.length > 0 };
  }

  refine(expression, context, take) {
    let node = unwrapped(expression);
    if (ts.isPrefixUnaryExpression(node) && node.operator === ts.SyntaxKind.ExclamationToken) {
      node = unwrapped(node.operand);
      take = !take;
    }
    if (!ts.isPropertyAccessExpression(node) || !ts.isIdentifier(node.expression)) return;
    const symbol = this.bindings.symbol(node.expression);
    const value = context.env.get(symbol);
    if (!value?.choice) return;
    const candidates = value.choice.filter((item) => {
      const test = truth(this.member(item, node.name.text, context));
      return test === take || test === DATA;
    });
    if (candidates.length) context.env.set(symbol, choice(candidates));
  }

  registrationContexts(node, initial) {
    const loops = [];
    for (let parent = node.parent; parent && !ts.isFunctionLike(parent); parent = parent.parent) {
      if (ts.isForOfStatement(parent)) loops.unshift(parent);
      else if (ts.isIterationStatement(parent, false) || ts.isIfStatement(parent) || ts.isSwitchStatement(parent)) {
        return [];
      }
    }
    let contexts = [initial];
    for (const loop of loops) {
      if (!ts.isVariableDeclarationList(loop.initializer)
        || !(loop.initializer.flags & ts.NodeFlags.Const)) return [];
      contexts = contexts.flatMap((context) => {
        const list = this.value(loop.expression, context);
        if (!Array.isArray(list) || list.length > 32) return [];
        return list.map((item) => {
          const child = { env: new Map(context.env), chain: [] };
          this.bind(loop.initializer.declarations[0].name, item, child);
          return child;
        });
      });
      if (contexts.length > 64) return [];
    }
    return contexts;
  }

  mountPlugins() {
    const root = this.bindings.exported(SERVER, 'buildServer');
    const mounts = new Map();
    if (!root || !ts.isFunctionDeclaration(root)) return mounts;

    const visit = (fn, context, prefix, ancestors) => {
      if (ancestors.has(fn) || ancestors.size >= 16) return;
      const parents = new Set([...ancestors, fn]);
      for (const call of this.bindings.mountCalls.get(fn) ?? []) {
        // A conditional or iterated mount needs control-flow proof. The
        // supported mounts are standalone calls in the component's scope.
        let statement = call.parent;
        if (ts.isAwaitExpression(statement)) statement = statement.parent;
        if (!ts.isExpressionStatement(statement) || statement.parent !== fn.body) continue;
        this.remaining = 16000;
        if (this.value(call.expression.expression, context) !== FASTIFY) continue;
        const plugin = this.value(call.arguments[0], context);
        if (!plugin?.fn || parents.has(plugin.fn)) continue;
        const setup = { ...context, setupPoint: call };
        const options = call.arguments[1] ? this.value(call.arguments[1], setup) : { fields: new Map() };
        const suffix = this.member(options, 'prefix', context);
        if (suffix !== undefined && (typeof suffix !== 'string' || suffix && !suffix.startsWith('/'))) continue;
        const mounted = prefix + (suffix ?? '').replace(/\/$/, '');
        const child = { env: new Map(plugin.env), chain: [], collect: false };
        if (plugin.fn.parameters[0]) this.bind(plugin.fn.parameters[0].name, FASTIFY, child);
        if (plugin.fn.parameters[1]) this.bind(plugin.fn.parameters[1].name, options, child);
        if (!mounts.has(plugin.fn)) mounts.set(plugin.fn, []);
        mounts.get(plugin.fn).push({ prefix: mounted, context: child });
        visit(plugin.fn, child, mounted, parents);
      }
    };
    const context = { env: new Map(), chain: [], collect: false };
    if (root.parameters[0]) this.bind(root.parameters[0].name, this.serverOptions(root, context), context);
    visit(root, context, '', new Set());
    return mounts;
  }

  route(route, mounts) {
    if (MENU_PORTS.has(route.path)) return 'menu_dispatch';
    if (!this.bindings.files.has(route.file)) return 'outside_modules';
    const matches = [];
    for (const node of this.bindings.registrations.get(route.file)) {
      const at = location(node);
      if (at.line < route.start_line || at.end_line > route.end_line) continue;
      const receiver = unwrapped(node.expression.expression);
      if (!ts.isIdentifier(receiver)) continue;
      const binding = this.bindings.symbol(receiver)?.valueDeclaration;
      if (!binding || !ts.isParameter(binding) || binding.parent.parameters[0] !== binding) continue;
      for (const mount of mounts.get(binding.parent) ?? []) {
        const initial = { ...mount.context, env: new Map(mount.context.env), setupPoint: node };
        for (const context of this.registrationContexts(node, initial)) {
          const method = node.expression.name.text;
          const descriptor = method === 'route' ? this.value(node.arguments[0], context) : undefined;
          const registered = descriptor ? this.member(descriptor, 'method', context) : method.toUpperCase();
          const url = descriptor ? this.member(descriptor, 'url', context) : this.value(node.arguments[0], context);
          if (!(registered === route.method || Array.isArray(registered) && registered.includes(route.method))
            || typeof url !== 'string' || !url.startsWith('/')) continue;
          const fullPath = mount.prefix + (mount.prefix && url === '/' ? '' : url);
          if (MENU_PORTS.has(fullPath) && (route.path === url || route.path === fullPath)) return 'menu_dispatch';
          if (route.path !== fullPath) continue;
          const handler = descriptor ? this.member(descriptor, 'handler', context)
            : this.value(node.arguments.at(-1), context);
          matches.push({ handler, context });
        }
      }
    }
    // Discard setup-time evaluation. Only execution from the chosen handler
    // can contribute table operations to this route.
    this.operations.clear();
    this.limits.clear();
    if (matches.length !== 1 || !matches[0].handler?.fn) return 'unresolved_registration';
    this.invoke(matches[0].handler, [DATA, DATA], { chain: [], collect: true }, true);
    return null;
  }
}

const { files, routes, tables } = JSON.parse(readFileSync(0, 'utf8'));
const bindings = new Bindings(files, tables);
console.log(JSON.stringify(routes.map((route) => {
  // Each route gets independent bindings at runtime as a handler may mutate
  // data captured by its plugin or the services passed in at registration.
  const trace = new RouteTrace(bindings);
  const mounts = trace.mountPlugins();
  trace.remaining = 16000;
  const status = trace.route(route, mounts);
  return { status, operations: [...trace.operations.values()], limits: [...trace.limits].sort() };
})));
