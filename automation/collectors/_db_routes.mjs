// Interpret a bounded subset of pinned TypeScript syntax. The compiler binds
// identifiers and parses offsets; this collector never emits or runs source code.
import { readFileSync } from 'node:fs';
import path from 'node:path';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const ts = require('../../apps/docs/node_modules/typescript/lib/typescript.js');
const DATA = Symbol('runtime data');
const OPAQUE = Symbol('unresolved value');
const METHODS = new Set(['get', 'post', 'put', 'patch', 'delete', 'head', 'options', 'route']);
const ARRAY_CALLBACKS = new Set(['map', 'flatMap', 'forEach', 'filter', 'some', 'every', 'find']);
const QUERY = new Set(['from', 'insert', 'update', 'delete', 'innerJoin', 'leftJoin', 'rightJoin', 'fullJoin']);
const MENU_PORTS = new Set(['/api/v1/menu-query', '/api/v1/menu-action']);
const alternatives = (value) => value?.choice ?? [value];
const truth = (value) => {
  if (value === DATA || value === OPAQUE || value?.choice) return value === OPAQUE ? OPAQUE : DATA;
  return Boolean(value);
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
    || ts.isNonNullExpression(node) || ts.isAwaitExpression(node))) node = node.expression;
  return node;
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
    for (const [file, source] of this.files) {
      const registrations = [];
      const visit = (node) => {
        if (ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression)
          && METHODS.has(node.expression.name.text)) registrations.push(node);
        ts.forEachChild(node, visit);
      };
      visit(source);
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
        if (match) {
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
    if (value?.type) return this.typedMember(value, key, context);
    if (Array.isArray(value)) return value[key];
    if (value === undefined || value === null) return undefined;
    return value?.fields && !value.open ? undefined : value === OPAQUE ? OPAQUE : DATA;
  }

  imported(declaration) {
    const clause = ts.isImportSpecifier(declaration) ? declaration.parent.parent : declaration.parent;
    const specifier = clause.parent.moduleSpecifier.text;
    const module = this.bindings.target(declaration.getSourceFile(), specifier);
    return { specifier, module };
  }

  declaration(declaration, context) {
    if (!declaration) return OPAQUE;
    if (declaration.table) return declaration;
    if (ts.isImportSpecifier(declaration) || ts.isNamespaceImport(declaration)) {
      const { specifier, module } = this.imported(declaration);
      const name = (declaration.propertyName ?? declaration.name).text;
      if (!module) {
        if (specifier === 'drizzle-orm' && (name === 'sql' || name === 'alias')) return { intrinsic: name };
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
    if (ts.isParameter(declaration)) return this.parameter(declaration, context);
    return DATA;
  }

  typeDeclaration(node) {
    if (!ts.isTypeReferenceNode(node) || !ts.isIdentifier(node.typeName)) return undefined;
    const declaration = this.bindings.symbol(node.typeName)?.declarations?.[0];
    if (declaration && ts.isImportSpecifier(declaration)) {
      const { module } = this.imported(declaration);
      return this.bindings.exported(module, (declaration.propertyName ?? declaration.name).text);
    }
    return declaration;
  }

  typed(type, context, seen = new Set()) {
    if (!type || seen.has(type)) return DATA;
    const next = new Set([...seen, type]);
    if (ts.isTypeReferenceNode(type)) {
      const name = type.typeName.getText();
      const inner = type.typeArguments?.[0];
      if (name === 'Pick' || name === 'Omit') {
        const second = type.typeArguments?.[1];
        const keys = (second && ts.isUnionTypeNode(second) ? second.types : [second])
          .map((key) => key && ts.isLiteralTypeNode(key) ? nameOf(key.literal) : undefined);
        return keys.includes(undefined) ? DATA : { type, inner, keys, pick: name === 'Pick' };
      }
      if (name === 'ReturnType' && inner && ts.isTypeQueryNode(inner)) {
        const factory = this.value(inner.exprName, context);
        return factory?.fn ? this.invoke(factory, [], { ...context, collect: false }) : OPAQUE;
      }
      const declaration = this.typeDeclaration(type);
      if (declaration && ts.isTypeAliasDeclaration(declaration)) return this.typed(declaration.type, context, next);
      if (declaration && ts.isInterfaceDeclaration(declaration)) return { type: declaration };
    }
    return ts.isTypeLiteralNode(type) ? { type } : DATA;
  }

  typedMember(value, key, context) {
    if (value.inner) {
      if (value.keys.includes(key) !== value.pick) return OPAQUE;
      return this.member(this.typed(value.inner, context), key, context);
    }
    const member = value.type.members.find((entry) => ts.isPropertySignature(entry) && nameOf(entry.name) === key);
    return member ? this.typed(member.type, context) : DATA;
  }

  parameter(parameter, context) {
    let type = parameter.type;
    const fn = parameter.parent;
    const owner = fn.parent;
    if (!type && ts.isVariableDeclaration(owner) && owner.type && ts.isTypeReferenceNode(owner.type)
      && owner.type.typeName.getText() === 'FastifyPluginAsync' && fn.parameters.indexOf(parameter) === 1) {
      type = owner.type.typeArguments?.[0];
    }
    return this.typed(type, context);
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
    if (context.env.has(symbol)) return context.env.get(symbol);
    if (node.text === 'undefined' && !symbol?.declarations?.length) return undefined;
    if (!symbol) return DATA;
    if (this.active.has(symbol)) return OPAQUE;
    this.active.add(symbol);
    try {
      const declaration = symbol.valueDeclaration ?? symbol.declarations?.[0];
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
      if (test === OPAQUE) return this.limit('unresolved_branch');
      if (test === DATA) return choice([this.value(node.whenTrue, context), this.value(node.whenFalse, context)]);
      return this.value(test ? node.whenTrue : node.whenFalse, context);
    }
    if (ts.isPrefixUnaryExpression(node) && node.operator === ts.SyntaxKind.ExclamationToken) {
      return choice(alternatives(this.value(node.operand, context)).map((value) => {
        const test = truth(value);
        return typeof test === 'boolean' ? !test : test;
      }));
    }
    if (ts.isBinaryExpression(node)) return this.binary(node, context);
    if (ts.isNewExpression(node)) {
      for (const arg of node.arguments ?? []) this.value(arg, context);
      return DATA;
    }
    if (ts.isTemplateExpression(node)) {
      for (const span of node.templateSpans) this.value(span.expression, context);
      return DATA;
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

  binary(node, context) {
    const op = node.operatorToken.kind;
    const left = this.value(node.left, context);
    if (op === ts.SyntaxKind.AmpersandAmpersandToken || op === ts.SyntaxKind.BarBarToken) {
      const takesRight = op === ts.SyntaxKind.AmpersandAmpersandToken;
      return choice(alternatives(left).map((item) => {
        const test = truth(item);
        if (test === OPAQUE) return this.limit('unresolved_branch');
        if (test === DATA) return choice([takesRight ? false : item, this.value(node.right, context)]);
        return test === takesRight ? this.value(node.right, context) : item;
      }));
    }
    const right = this.value(node.right, context);
    if (op === ts.SyntaxKind.EqualsEqualsEqualsToken || op === ts.SyntaxKind.ExclamationEqualsEqualsToken) {
      return choice(alternatives(left).flatMap((a) => alternatives(right).map((b) => {
        if (a === OPAQUE || b === OPAQUE) return OPAQUE;
        if (a === DATA || b === DATA) return DATA;
        return (a === b) === (op === ts.SyntaxKind.EqualsEqualsEqualsToken);
      })));
    }
    return DATA;
  }

  call(node, context) {
    const callee = unwrapped(node.expression);
    const receiver = ts.isPropertyAccessExpression(callee) ? this.value(callee.expression, context) : undefined;
    const value = ts.isPropertyAccessExpression(callee) ? this.member(receiver, callee.name.text, context)
      : this.value(callee, context);
    const args = node.arguments.map((arg) => this.value(arg, context));
    if (value?.intrinsic === 'alias') return args[0]?.table ? args[0] : OPAQUE;
    if (value?.fn) return this.invoke(value, args, context);
    if (ts.isPropertyAccessExpression(callee)) {
      const method = callee.name.text;
      if (Array.isArray(receiver) && method === 'includes' && args[0] !== DATA && args[0] !== OPAQUE) {
        return receiver.includes(args[0]);
      }
      if (Array.isArray(receiver) && method === 'find' && args[0]?.fn) {
        if (receiver.length > 32) return this.limit('analysis_budget');
        const options = [];
        for (const entry of receiver) {
          const match = truth(this.invoke(args[0], [entry], context, true));
          if (match === OPAQUE) return this.limit('unresolved_branch');
          if (match === true) return choice([...options, entry]);
          if (match === DATA) options.push(entry);
        }
        return choice([...options, undefined]);
      }
      if (value === DATA && QUERY.has(method) && args[0]?.table) {
        this.record(location(node, callee.name.getStart()), context, { table: args[0].table });
      }
      if (value === DATA && method === 'execute') {
        for (const arg of alternatives(args[0])) {
          if (arg?.sql) this.record(arg.source, context, { sql: arg.sql });
        }
      }
      // These APIs invoke their callback arguments. Merely passing a function
      // to an otherwise unresolved call is insufficient to visit its body.
      if (value === DATA && method === 'transaction' && args[0]?.fn) {
        return this.invoke(args[0], [DATA], context);
      }
      if (Array.isArray(receiver) && ARRAY_CALLBACKS.has(method)
        && args[0]?.fn) {
        if (receiver.length > 32) return this.limit('analysis_budget');
        // some/every can short-circuit before reaching later elements.
        for (const [index, item] of receiver.entries()) {
          const result = this.invoke(args[0], [item, index, receiver], context);
          if (method === 'some' || method === 'every') {
            const test = truth(result);
            if (test === OPAQUE) return this.limit('unresolved_branch');
            if (test === (method === 'some')) return test;
          }
        }
        return DATA;
      }
      if (value === DATA && ARRAY_CALLBACKS.has(method) && args[0]?.fn) {
        this.limit('dynamic_loop');
        return DATA;
      }
    }
    if (value === OPAQUE || value?.choice || args.some((arg) => arg?.fn)
      || ts.isElementAccessExpression(callee)) {
      return this.limit('unresolved_call');
    }
    return DATA;
  }

  sql(node, context) {
    const tag = this.value(node.tag, context);
    if (tag?.intrinsic !== 'sql' && !(ts.isIdentifier(node.tag) && node.tag.text === 'sql'
      && !this.bindings.symbol(node.tag))) return OPAQUE;
    const template = node.template;
    let sql = ts.isTemplateExpression(template) ? template.head.text : template.text;
    for (const span of template.templateSpans ?? []) {
      const value = this.value(span.expression, context);
      sql += (value?.table ?? '__dynamic_value__') + span.literal.text;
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
      const context = { env: new Map(env), chain, collect: caller.collect };
      fn.parameters.forEach((param, index) => {
        const passed = args[index];
        const value = passed === undefined && param.initializer ? this.value(param.initializer, context)
          : passed === DATA || index >= args.length ? this.parameter(param, context) : passed;
        this.bind(param.name, value, context);
      });
      if (!fn.body) return OPAQUE;
      const flow = ts.isBlock(fn.body) ? this.block(fn.body.statements, context)
        : { returns: [this.value(fn.body, context)] };
      const result = choice([...flow.returns, ...(flow.next ? [undefined] : [])]);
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
      const immutable = node.declarationList.flags & ts.NodeFlags.Const;
      for (const declaration of node.declarationList.declarations) {
        const value = declaration.initializer ? this.value(declaration.initializer, context) : DATA;
        this.bind(declaration.name, immutable ? value : DATA, context);
      }
    } else if (ts.isExpressionStatement(node)) {
      this.value(node.expression, context);
    } else if (ts.isIfStatement(node)) {
      return this.branch(node, context);
    } else if (ts.isSwitchStatement(node)) {
      const value = this.value(node.expression, context);
      if (value === DATA || value === OPAQUE || value?.choice) {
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
      if (Array.isArray(list) && list.length <= 32) {
        const returns = [];
        for (const item of list) {
          const child = { ...context, env: new Map(context.env) };
          this.bind(node.initializer.declarations[0].name, item, child);
          const flow = this.statement(node.statement, child);
          returns.push(...flow.returns);
          if (!flow.next) return { returns, next: false };
        }
        return { returns, next: true };
      }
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
    for (const [take, branch] of [[true, node.thenStatement], [false, node.elseStatement]]) {
      if (!outcomes.has(take) && !outcomes.has(DATA)) continue;
      const child = { ...context, env: new Map(context.env) };
      const flow = branch ? this.statement(branch, child) : { returns: [], next: true };
      if (flow.next) continuing.push(take);
      returns.push(...flow.returns);
    }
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

  registrationContexts(node) {
    const loops = [];
    for (let parent = node.parent; parent && !ts.isFunctionLike(parent); parent = parent.parent) {
      if (ts.isForOfStatement(parent)) loops.unshift(parent);
      else if (ts.isIterationStatement(parent, false) || ts.isIfStatement(parent) || ts.isSwitchStatement(parent)) {
        return [];
      }
    }
    let contexts = [{ env: new Map(), chain: [] }];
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

  route(route) {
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
      for (const context of this.registrationContexts(node)) {
        const method = node.expression.name.text;
        const descriptor = method === 'route' ? this.value(node.arguments[0], context) : undefined;
        const registered = descriptor ? this.member(descriptor, 'method', context) : method.toUpperCase();
        const url = descriptor ? this.member(descriptor, 'url', context) : this.value(node.arguments[0], context);
        if (!(registered === route.method || Array.isArray(registered) && registered.includes(route.method))
          || typeof url !== 'string' || !(route.path === url || url.startsWith('/') && route.path.endsWith(url))) continue;
        const handler = descriptor ? this.member(descriptor, 'handler', context)
          : this.value(node.arguments.at(-1), context);
        matches.push({ handler, context });
      }
    }
    // Discard setup-time evaluation. Only execution from the chosen handler
    // can contribute table operations to this route.
    this.operations.clear();
    this.limits.clear();
    if (matches.length !== 1 || !matches[0].handler?.fn) return 'unresolved_registration';
    const { handler, context } = matches[0];
    this.invoke(handler, [DATA, DATA], context, true);
    return null;
  }
}

const { files, routes, tables } = JSON.parse(readFileSync(0, 'utf8'));
const bindings = new Bindings(files, tables);
console.log(JSON.stringify(routes.map((route) => {
  const trace = new RouteTrace(bindings);
  const status = trace.route(route);
  return { status, operations: [...trace.operations.values()], limits: [...trace.limits].sort() };
})));
