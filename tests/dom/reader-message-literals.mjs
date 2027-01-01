// Every string a shipped browser script could show a reader, for tests/test_reader_messages.py.
//
//   node tests/dom/reader-message-literals.mjs <file.js>...
//
// Parses each file with the TypeScript compiler's own parser, which tells a regular
// expression from a division and a template's text from its expressions, and prints one
// JSON array of records:
//
//   {file, line, kind, text, expressions, context, functions, callee, caught, exception, sink}
//
// kind is "string" or "template". text is the literal's own characters; a template's
// expressions are joined into it as `${…}`, and their source is in expressions. context
// says where the literal sits, because a literal no reader sees is not a message:
//
//   "console"  an argument of a console.* call, which only a developer reads
//   "thrown"   an argument of `new Error(...)` or another built-in error, which reaches a
//              reader only through a read of its `.message`, which the check sees
//   "module"   an import, export, or dynamic import specifier
//   "key"      a property name, or the key of an element access
//   "compare"  an operand of ===, !==, ==, !=, or `in`, or a switch case
//   "text"     anything else: a value the code may set into the page
//
// sink (on "string" and "template" records) is "accessible" when deterministic AST flow
// proves the literal reaches only non-visual accessible-name or tooltip/placeholder sinks
// (`aria-label`, `sr-only`, `createLoadingProgress(..., label)`, `renderIndexProgress`
// descriptor `label`, `createTallyProgress` option `label`, `mountInfiniteScrollSentinel`
// option `label`, `mountOperationalStatus` models with `state: "working"`, `data-tip-text`,
// `<input placeholder>`), and "visible" otherwise.
//
// functions names the functions around the literal, innermost first, so the check can tell
// a notice's builder; callee is the call the literal is the first argument of, such as
// `element` in `element("ul")`.
//
// It also prints a record of kind "access" for each read of `.message` or `.stack` off a
// value (including object destructuring off an exception value), and of kind "stringified"
// for each `String(x)`, with the source as its text; caught is true when x is a catch
// clause's binding or a `.catch()`/`.then(_, fn)` callback's parameter, and exception is
// true when deterministic AST + JSDoc flow knows x holds an exception (caught bindings,
// `new *Error(...)`, `x instanceof *Error`, JSDoc `@param`/`@type` naming `Error`,
// `DOMException`, or `*Error`, propagated through local aliases, destructuring, and
// same-file helper calls, and cleared by explicit non-Error `@type` casts). It prints a
// record of kind "caught-value" for each caught/exception binding written into text as it
// is: a template's expression, an operand of `+`, or the value assigned to a property, as
// `note.textContent = error` writes it. And it prints a record of kind "call" for each call
// of a function named `shortCommit`, which names a commit by its ID.
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);
const ts = require("typescript");

const COMPARISON = new Set([
  ts.SyntaxKind.EqualsEqualsEqualsToken,
  ts.SyntaxKind.ExclamationEqualsEqualsToken,
  ts.SyntaxKind.EqualsEqualsToken,
  ts.SyntaxKind.ExclamationEqualsToken,
  ts.SyntaxKind.InKeyword,
]);

const BUILT_IN_ERRORS = new Set([
  "Error",
  "TypeError",
  "RangeError",
  "SyntaxError",
  "ReferenceError",
  "DOMException",
]);

/** @param {string} name */
function isErrorTypeName(name) {
  return name === "Error" || name === "DOMException" || name.endsWith("Error");
}

/**
 * Whether a TypeScript/JSDoc type node names Error, DOMException, or `*Error`.
 * @param {import("typescript").TypeNode | undefined} typeNode
 * @returns {boolean}
 */
function typeNodeIsError(typeNode) {
  if (!typeNode) {
    return false;
  }
  if (ts.isParenthesizedTypeNode(typeNode)) {
    return typeNodeIsError(typeNode.type);
  }
  if (ts.isUnionTypeNode(typeNode) || ts.isIntersectionTypeNode(typeNode)) {
    return typeNode.types.some(typeNodeIsError);
  }
  if (ts.isTypeReferenceNode(typeNode)) {
    const name = typeNode.typeName;
    if (ts.isIdentifier(name)) {
      return isErrorTypeName(name.text);
    }
    if (ts.isQualifiedName(name)) {
      return isErrorTypeName(name.right.text);
    }
  }
  return false;
}

/**
 * Return the explicit JSDoc `@type` node attached to *node* (e.g. a cast on a
 * parenthesized expression or a variable declaration/statement), or `undefined`.
 * @param {import("typescript").Node} node
 * @returns {import("typescript").TypeNode | undefined}
 */
function jsDocTypeOf(node) {
  const own = ts.getJSDocType(node);
  if (own) {
    return own;
  }
  if (
    ts.isVariableDeclaration(node) &&
    node.parent &&
    ts.isVariableDeclarationList(node.parent) &&
    node.parent.declarations.length === 1 &&
    node.parent.parent &&
    ts.isVariableStatement(node.parent.parent)
  ) {
    return ts.getJSDocType(node.parent.parent);
  }
  return undefined;
}

/**
 * Return the JSDoc `@param` type node matching *paramName* on *fn*, or `undefined`.
 * @param {import("typescript").FunctionLikeDeclarationBase} fn
 * @param {string} paramName
 * @returns {import("typescript").TypeNode | undefined}
 */
function jsDocParamType(fn, paramName) {
  for (const tag of ts.getJSDocTags(fn)) {
    if (
      ts.isJSDocParameterTag(tag) &&
      ts.isIdentifier(tag.name) &&
      tag.name.text === paramName &&
      tag.typeExpression
    ) {
      return tag.typeExpression.type;
    }
  }
  return undefined;
}

/**
 * Bind every identifier inside *name* (plain identifier or destructuring pattern) to
 * its AST binding node inside *env*.
 * @param {import("typescript").BindingName} name
 * @param {import("typescript").Node} decl
 * @param {Map<string, import("typescript").Node>} env
 */
function bindPattern(name, decl, env) {
  if (ts.isIdentifier(name)) {
    env.set(name.text, decl);
    return;
  }
  if (ts.isObjectBindingPattern(name) || ts.isArrayBindingPattern(name)) {
    for (const element of name.elements) {
      if (ts.isBindingElement(element)) {
        bindPattern(element.name, element, env);
      }
    }
  }
}

/**
 * Whether *expr* is `targetDecl instanceof *Error` (or a conjunction containing one).
 * @param {import("typescript").Expression} expr
 * @param {import("typescript").Node} targetDecl
 * @param {Map<import("typescript").Identifier, import("typescript").Node>} declOf
 * @returns {boolean}
 */
function conditionChecksInstanceOfError(expr, targetDecl, declOf) {
  let node = expr;
  while (
    ts.isParenthesizedExpression(node) ||
    ts.isNonNullExpression(node) ||
    ts.isAsExpression(node) ||
    ts.isTypeAssertionExpression(node)
  ) {
    node = node.expression;
  }
  if (ts.isBinaryExpression(node)) {
    if (node.operatorToken.kind === ts.SyntaxKind.AmpersandAmpersandToken) {
      return (
        conditionChecksInstanceOfError(node.left, targetDecl, declOf) ||
        conditionChecksInstanceOfError(node.right, targetDecl, declOf)
      );
    }
    if (node.operatorToken.kind === ts.SyntaxKind.InstanceOfKeyword) {
      let left = node.left;
      while (ts.isParenthesizedExpression(left)) {
        left = left.expression;
      }
      if (!ts.isIdentifier(left) || declOf.get(left) !== targetDecl) {
        return false;
      }
      let right = node.right;
      while (ts.isParenthesizedExpression(right)) {
        right = right.expression;
      }
      if (ts.isIdentifier(right)) {
        return isErrorTypeName(right.text);
      }
      if (ts.isPropertyAccessExpression(right)) {
        return isErrorTypeName(right.name.text);
      }
    }
  }
  return false;
}

/**
 * Whether *targetDecl* is refined to an error type at *node* by an enclosing
 * `if (x instanceof *Error)`, ternary, or `&&` guard.
 * @param {import("typescript").Node} node
 * @param {import("typescript").Node | undefined} targetDecl
 * @param {Map<import("typescript").Identifier, import("typescript").Node>} declOf
 * @returns {boolean}
 */
function isRefinedInstanceOfError(node, targetDecl, declOf) {
  if (!targetDecl) {
    return false;
  }
  for (let at = node; at.parent; at = at.parent) {
    const parent = at.parent;
    if (ts.isIfStatement(parent) && parent.thenStatement === at) {
      if (conditionChecksInstanceOfError(parent.expression, targetDecl, declOf)) {
        return true;
      }
    } else if (ts.isConditionalExpression(parent) && parent.whenTrue === at) {
      if (conditionChecksInstanceOfError(parent.condition, targetDecl, declOf)) {
        return true;
      }
    } else if (
      ts.isBinaryExpression(parent) &&
      parent.operatorToken.kind === ts.SyntaxKind.AmpersandAmpersandToken &&
      parent.right === at
    ) {
      if (conditionChecksInstanceOfError(parent.left, targetDecl, declOf)) {
        return true;
      }
    } else if (ts.isFunctionLike(parent)) {
      break;
    }
  }
  return false;
}

/**
 * Build deterministic AST + JSDoc exception flow information for *tree*.
 * @param {import("typescript").SourceFile} tree
 */
function analyzeExceptions(tree) {
  /** @type {Map<import("typescript").Identifier, import("typescript").Node>} */
  const declOf = new Map();
  /** @type {Set<import("typescript").Node>} */
  const caughtDecls = new Set();
  /** @type {Set<import("typescript").Node>} */
  const exceptionDecls = new Set();
  /** @type {Set<import("typescript").Node>} */
  const nonErrorDecls = new Set();
  /** @type {{decl: import("typescript").Node, init: import("typescript").Expression, overrideType: import("typescript").TypeNode | undefined}[]} */
  const varInits = [];
  /** @type {{targetDecl: import("typescript").Node, rhs: import("typescript").Expression}[]} */
  const assignments = [];
  /** @type {{targetFn: import("typescript").FunctionLikeDeclarationBase, args: readonly import("typescript").Expression[]}[]} */
  const helperCalls = [];
  /** @type {WeakMap<import("typescript").Node, import("typescript").FunctionLikeDeclarationBase>} */
  const declToFn = new WeakMap();

  /** @param {import("typescript").FunctionLikeDeclarationBase} fn */
  function isCatchCallback(fn) {
    const call = fn.parent;
    if (call && ts.isCallExpression(call) && ts.isPropertyAccessExpression(call.expression)) {
      const method = call.expression.name.text;
      return method === "catch" || (method === "then" && call.arguments[1] === fn);
    }
    return false;
  }

  /**
   * Collect declarations belonging directly to a lexical block/sourcefile (plus
   * hoisted `var` and function declarations).
   * @param {readonly import("typescript").Statement[]} statements
   * @param {Map<string, import("typescript").Node>} env
   * @param {Map<string, import("typescript").Node>} varEnv
   */
  function predeclareStatements(statements, env, varEnv) {
    for (const stmt of statements) {
      if (ts.isVariableStatement(stmt)) {
        const targetEnv =
          (stmt.declarationList.flags & ts.NodeFlags.BlockScoped) === 0 ? varEnv : env;
        for (const decl of stmt.declarationList.declarations) {
          bindPattern(decl.name, decl, targetEnv);
          if (
            ts.isIdentifier(decl.name) &&
            decl.initializer &&
            (ts.isArrowFunction(decl.initializer) || ts.isFunctionExpression(decl.initializer))
          ) {
            declToFn.set(decl, decl.initializer);
          }
        }
      } else if (ts.isFunctionDeclaration(stmt) && stmt.name) {
        varEnv.set(stmt.name.text, stmt);
        env.set(stmt.name.text, stmt);
        declToFn.set(stmt, stmt);
      }
    }
  }

  /**
   * @param {import("typescript").Node} node
   * @param {Map<string, import("typescript").Node>} env
   * @param {Map<string, import("typescript").Node>} [varEnv]
   */
  function walkScope(node, env, varEnv = env) {
    if (ts.isSourceFile(node)) {
      const inner = new Map(env);
      predeclareStatements(node.statements, inner, inner);
      ts.forEachChild(node, (child) => walkScope(child, inner, inner));
      return;
    }
    if (ts.isBlock(node)) {
      const inner = new Map(env);
      predeclareStatements(node.statements, inner, varEnv);
      ts.forEachChild(node, (child) => walkScope(child, inner, varEnv));
      return;
    }
    if (ts.isCaseBlock(node)) {
      const inner = new Map(env);
      for (const clause of node.clauses) {
        predeclareStatements(clause.statements, inner, varEnv);
      }
      ts.forEachChild(node, (child) => walkScope(child, inner, varEnv));
      return;
    }
    if (ts.isCatchClause(node)) {
      const inner = new Map(env);
      if (node.variableDeclaration) {
        bindPattern(node.variableDeclaration.name, node.variableDeclaration, inner);
        if (ts.isIdentifier(node.variableDeclaration.name)) {
          caughtDecls.add(node.variableDeclaration);
          exceptionDecls.add(node.variableDeclaration);
        } else if (ts.isObjectBindingPattern(node.variableDeclaration.name)) {
          for (const el of node.variableDeclaration.name.elements) {
            caughtDecls.add(el);
            exceptionDecls.add(el);
          }
        }
      }
      walkScope(node.block, inner, varEnv);
      return;
    }
    if (ts.isForStatement(node) || ts.isForInStatement(node) || ts.isForOfStatement(node)) {
      const inner = new Map(env);
      if (node.initializer && ts.isVariableDeclarationList(node.initializer)) {
        const targetEnv =
          (node.initializer.flags & ts.NodeFlags.BlockScoped) === 0 ? varEnv : inner;
        for (const decl of node.initializer.declarations) {
          bindPattern(decl.name, decl, targetEnv);
        }
      }
      ts.forEachChild(node, (child) => walkScope(child, inner, varEnv));
      return;
    }
    if (ts.isFunctionLike(node)) {
      const inner = new Map(env);
      const isCaughtFn = isCatchCallback(node);
      for (const param of node.parameters) {
        bindPattern(param.name, param, inner);
        if (ts.isIdentifier(param.name)) {
          if (isCaughtFn) {
            caughtDecls.add(param);
            exceptionDecls.add(param);
          }
          const paramType = jsDocParamType(node, param.name.text);
          if (paramType) {
            if (typeNodeIsError(paramType)) {
              exceptionDecls.add(param);
            } else {
              nonErrorDecls.add(param);
            }
          }
        } else if (isCaughtFn && ts.isObjectBindingPattern(param.name)) {
          for (const el of param.name.elements) {
            caughtDecls.add(el);
            exceptionDecls.add(el);
          }
        }
        if (param.initializer) {
          walkScope(param.initializer, inner, inner);
        }
      }
      if (node.body) {
        walkScope(node.body, inner, inner);
      }
      return;
    }
    if (ts.isVariableDeclaration(node)) {
      const declaredType = jsDocTypeOf(node);
      if (node.initializer) {
        walkScope(node.initializer, env, varEnv);
        if (ts.isIdentifier(node.name)) {
          varInits.push({
            decl: node,
            init: node.initializer,
            overrideType: declaredType,
          });
        }
      }
      if (ts.isIdentifier(node.name) && declaredType) {
        if (typeNodeIsError(declaredType)) {
          exceptionDecls.add(node);
        } else {
          nonErrorDecls.add(node);
        }
      }
      return;
    }
    if (
      ts.isBinaryExpression(node) &&
      node.operatorToken.kind === ts.SyntaxKind.EqualsToken &&
      ts.isIdentifier(node.left)
    ) {
      const targetDecl = env.get(node.left.text);
      if (targetDecl) {
        declOf.set(node.left, targetDecl);
        assignments.push({ targetDecl, rhs: node.right });
      }
      walkScope(node.right, env, varEnv);
      return;
    }
    if (ts.isCallExpression(node)) {
      const callee = node.expression;
      if (ts.isIdentifier(callee) && node.arguments.length > 0) {
        const targetDecl = env.get(callee.text);
        const targetFn = targetDecl ? declToFn.get(targetDecl) : undefined;
        if (targetFn) {
          helperCalls.push({ targetFn, args: node.arguments });
        }
      }
      ts.forEachChild(node, (child) => walkScope(child, env, varEnv));
      return;
    }
    if (ts.isIdentifier(node)) {
      const parent = node.parent;
      const isPropertyName =
        parent &&
        ((ts.isPropertyAccessExpression(parent) && parent.name === node) ||
          (ts.isPropertyAssignment(parent) && parent.name === node) ||
          (ts.isMethodDeclaration(parent) && parent.name === node) ||
          (ts.isPropertyDeclaration(parent) && parent.name === node) ||
          (ts.isBindingElement(parent) && parent.propertyName === node));
      if (!isPropertyName) {
        const decl = env.get(node.text);
        if (decl) {
          declOf.set(node, decl);
        }
      }
      return;
    }
    ts.forEachChild(node, (child) => walkScope(child, env));
  }

  walkScope(tree, new Map());

  /**
   * Whether *expr* holds an exception value according to the current `exceptionDecls`
   * set, `new *Error(...)`, `instanceof *Error` guards, and JSDoc `@type` casts.
   * @param {import("typescript").Expression} expr
   * @returns {boolean}
   */
  function exprIsException(expr) {
    /** @type {import("typescript").Expression} */
    let node = expr;
    while (true) {
      if (ts.isParenthesizedExpression(node)) {
        const castType = jsDocTypeOf(node);
        if (castType) {
          return typeNodeIsError(castType);
        }
        node = node.expression;
        continue;
      }
      if (
        ts.isNonNullExpression(node) ||
        ts.isAsExpression(node) ||
        ts.isTypeAssertionExpression(node)
      ) {
        node = node.expression;
        continue;
      }
      break;
    }
    if (
      ts.isNewExpression(node) &&
      ts.isIdentifier(node.expression) &&
      isErrorTypeName(node.expression.text)
    ) {
      return true;
    }
    if (ts.isIdentifier(node)) {
      const decl = declOf.get(node);
      if (decl && exceptionDecls.has(decl)) {
        return true;
      }
      return isRefinedInstanceOfError(node, decl, declOf);
    }
    if (ts.isConditionalExpression(node)) {
      return exprIsException(node.whenTrue) || exprIsException(node.whenFalse);
    }
    if (ts.isBinaryExpression(node)) {
      const kind = node.operatorToken.kind;
      if (kind === ts.SyntaxKind.BarBarToken || kind === ts.SyntaxKind.QuestionQuestionToken) {
        return exprIsException(node.left) || exprIsException(node.right);
      }
      if (kind === ts.SyntaxKind.AmpersandAmpersandToken) {
        return exprIsException(node.right);
      }
    }
    return false;
  }

  // Fixed-point propagation for aliases, assignments, and same-file helper calls.
  const MAX_ITERATIONS = 16;
  for (let iteration = 0; iteration < MAX_ITERATIONS; iteration++) {
    let changed = false;
    for (const { decl, init, overrideType } of varInits) {
      if (exceptionDecls.has(decl)) {
        continue;
      }
      if (overrideType) {
        if (typeNodeIsError(overrideType)) {
          exceptionDecls.add(decl);
          changed = true;
        }
        continue;
      }
      if (exprIsException(init)) {
        exceptionDecls.add(decl);
        changed = true;
      }
    }
    for (const { targetDecl, rhs } of assignments) {
      if (
        !nonErrorDecls.has(targetDecl) &&
        !exceptionDecls.has(targetDecl) &&
        exprIsException(rhs)
      ) {
        exceptionDecls.add(targetDecl);
        changed = true;
      }
    }
    for (const { targetFn, args } of helperCalls) {
      for (let i = 0; i < targetFn.parameters.length && i < args.length; i++) {
        const param = targetFn.parameters[i];
        if (param.dotDotDotToken || !ts.isIdentifier(param.name)) {
          continue;
        }
        if (!nonErrorDecls.has(param) && !exceptionDecls.has(param) && exprIsException(args[i])) {
          exceptionDecls.add(param);
          changed = true;
        }
      }
    }
    if (!changed) {
      break;
    }
  }

  return {
    declOf,
    caughtDecls,
    exceptionDecls,
    exprIsException,
    /** @param {import("typescript").Expression} expr */
    exprIsCaught(expr) {
      let node = expr;
      while (ts.isParenthesizedExpression(node) || ts.isNonNullExpression(node)) {
        node = node.expression;
      }
      if (!ts.isIdentifier(node)) {
        return false;
      }
      const decl = declOf.get(node);
      return Boolean(decl && caughtDecls.has(decl));
    },
  };
}

// The names a script reaches the global object by, so `global.console.warn(...)` is the
// console as `console.warn(...)` is.
const GLOBALS = new Set(["global", "globalThis", "window", "self"]);

/** @param {import("typescript").Node} node */
function isConsole(node) {
  if (ts.isIdentifier(node)) {
    return node.text === "console";
  }
  return (
    ts.isPropertyAccessExpression(node) &&
    node.name.text === "console" &&
    ts.isIdentifier(node.expression) &&
    GLOBALS.has(node.expression.text)
  );
}

/** @param {import("typescript").Node} node */
function isConsoleCall(node) {
  if (!ts.isCallExpression(node)) {
    return false;
  }
  const callee = node.expression;
  return ts.isPropertyAccessExpression(callee) && isConsole(callee.expression);
}

/**
 * Whether the identifier *node* is written into text as it is: a template's expression, an
 * operand of `+`, or the value assigned to a property.
 * @param {import("typescript").Node} node
 */
function isWrittenAsText(node) {
  const parent = node.parent;
  if (!parent) {
    return false;
  }
  if (ts.isTemplateSpan(parent) && parent.expression === node) {
    return true;
  }
  if (!ts.isBinaryExpression(parent)) {
    return false;
  }
  const operator = parent.operatorToken.kind;
  if (operator === ts.SyntaxKind.PlusToken) {
    return true;
  }
  return (
    (operator === ts.SyntaxKind.EqualsToken || operator === ts.SyntaxKind.PlusEqualsToken) &&
    parent.right === node &&
    (ts.isPropertyAccessExpression(parent.left) || ts.isElementAccessExpression(parent.left))
  );
}

/**
 * Where a literal sits, from the nearest ancestor that decides it.
 * @param {import("typescript").Node} node
 */
function contextOf(node) {
  const parent = node.parent;
  if (
    parent &&
    (ts.isImportDeclaration(parent) ||
      ts.isExportDeclaration(parent) ||
      ts.isExternalModuleReference(parent) ||
      (ts.isCallExpression(parent) && parent.expression.kind === ts.SyntaxKind.ImportKeyword))
  ) {
    return "module";
  }
  if (
    parent &&
    ((ts.isPropertyAssignment(parent) && parent.name === node) ||
      (ts.isElementAccessExpression(parent) && parent.argumentExpression === node) ||
      (ts.isMethodDeclaration(parent) && parent.name === node) ||
      (ts.isPropertyDeclaration(parent) && parent.name === node))
  ) {
    return "key";
  }
  if (
    parent &&
    ((ts.isBinaryExpression(parent) && COMPARISON.has(parent.operatorToken.kind)) ||
      ts.isCaseClause(parent))
  ) {
    return "compare";
  }
  for (let at = node.parent; at; at = at.parent) {
    if (isConsoleCall(at)) {
      return "console";
    }
    if (
      ts.isNewExpression(at) &&
      ts.isIdentifier(at.expression) &&
      BUILT_IN_ERRORS.has(at.expression.text)
    ) {
      return "thrown";
    }
    if (ts.isSourceFile(at)) {
      break;
    }
  }
  return "text";
}

/**
 * A function's name: its declaration's, or the variable, property, or method it is.
 * @param {import("typescript").Node} node
 */
function functionName(node) {
  if (node.name && ts.isIdentifier(node.name)) {
    return node.name.text;
  }
  const parent = node.parent;
  if (
    parent &&
    (ts.isVariableDeclaration(parent) || ts.isPropertyAssignment(parent)) &&
    ts.isIdentifier(parent.name)
  ) {
    return parent.name.text;
  }
  return "";
}

/** @param {import("typescript").Node} node */
function functionsAround(node) {
  const names = [];
  for (let at = node.parent; at; at = at.parent) {
    if (ts.isFunctionLike(at)) {
      const name = functionName(at);
      if (name) {
        names.push(name);
      }
    }
  }
  return names;
}

/** @param {import("typescript").Node} node */
function calleeOf(node) {
  const parent = node.parent;
  if (parent && ts.isCallExpression(parent) && parent.arguments[0] === node) {
    const callee = parent.expression;
    if (ts.isIdentifier(callee)) {
      return callee.text;
    }
    if (ts.isPropertyAccessExpression(callee)) {
      return callee.name.text;
    }
  }
  return "";
}

/**
 * Unwrap parens, `as` / non-null assertions, and simple conditional fallbacks to detect
 * expressions reading a `.last_refresh` property (e.g. `meta?.last_refresh`).
 * @param {import("typescript").Expression} expr
 */
function isLastRefreshAccess(expr) {
  let node = expr;
  while (node) {
    if (
      ts.isParenthesizedExpression(node) ||
      ts.isNonNullExpression(node) ||
      ts.isAsExpression(node) ||
      ts.isTypeAssertionExpression(node)
    ) {
      node = node.expression;
      continue;
    }
    if (ts.isPropertyAccessExpression(node) && node.name.text === "last_refresh") {
      return true;
    }
    if (
      ts.isElementAccessExpression(node) &&
      ts.isStringLiteral(node.argumentExpression) &&
      node.argumentExpression.text === "last_refresh"
    ) {
      return true;
    }
    if (ts.isConditionalExpression(node)) {
      return isLastRefreshAccess(node.whenTrue) || isLastRefreshAccess(node.whenFalse);
    }
    if (ts.isBinaryExpression(node)) {
      const kind = node.operatorToken.kind;
      if (
        kind === ts.SyntaxKind.AmpersandAmpersandToken ||
        kind === ts.SyntaxKind.BarBarToken ||
        kind === ts.SyntaxKind.QuestionQuestionToken
      ) {
        return isLastRefreshAccess(node.right) || isLastRefreshAccess(node.left);
      }
    }
    return false;
  }
  return false;
}

/**
 * Whether *expr* is either a direct `.last_refresh` read or an identifier bound to one.
 * @param {import("typescript").Expression} expr
 * @param {Set<string>} refreshBindings
 */
function isRefreshStampExpr(expr, refreshBindings) {
  let node = expr;
  while (
    ts.isParenthesizedExpression(node) ||
    ts.isNonNullExpression(node) ||
    ts.isAsExpression(node) ||
    ts.isTypeAssertionExpression(node)
  ) {
    node = node.expression;
  }
  if (ts.isIdentifier(node)) {
    return refreshBindings.has(node.text);
  }
  return isLastRefreshAccess(node);
}

const ACCESSIBLE_ATTRS = new Set(["aria-label", "data-tip-text", "placeholder"]);
const ACCESSIBLE_PROPS = new Set(["aria-label", "ariaLabel", "data-tip-text"]);
const PLACEHOLDER_ELEMENT_TAGS = new Set(["input", "textarea"]);
const SR_ONLY_RE = /\bsr-only\b/;

/**
 * Return the static property name string of a property assignment or element access,
 * or `null` if dynamic.
 * @param {import("typescript").PropertyName} name
 * @returns {string | null}
 */
function staticPropertyName(name) {
  if (
    ts.isIdentifier(name) ||
    ts.isStringLiteral(name) ||
    ts.isNoSubstitutionTemplateLiteral(name)
  ) {
    return name.text;
  }
  return null;
}

/**
 * Whether *expr* is a string literal (or template with no substitutions) equal to *expected*,
 * or matching *regex*.
 * @param {import("typescript").Expression | undefined} expr
 * @returns {string | null}
 */
function staticString(expr) {
  if (!expr) {
    return null;
  }
  let node = expr;
  while (
    ts.isParenthesizedExpression(node) ||
    ts.isAsExpression(node) ||
    ts.isNonNullExpression(node) ||
    ts.isTypeAssertionExpression(node)
  ) {
    node = node.expression;
  }
  if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) {
    return node.text;
  }
  return null;
}

/**
 * Whether an object literal expression sets `class` or `className` to include `sr-only`.
 * @param {import("typescript").Expression | undefined} expr
 * @returns {boolean}
 */
function objectHasSrOnlyClass(expr) {
  if (!expr || !ts.isObjectLiteralExpression(expr)) {
    return false;
  }
  for (const prop of expr.properties) {
    if (!ts.isPropertyAssignment(prop)) {
      continue;
    }
    const key = staticPropertyName(prop.name);
    if (key === "class" || key === "className") {
      const value = staticString(prop.initializer);
      if (value !== null && SR_ONLY_RE.test(value)) {
        return true;
      }
    }
  }
  return false;
}

/**
 * Check whether *stateExpr* evaluates to `"working"` on the same conditional guard chain
 * that leads to *node* inside a sibling `text` property (e.g.
 * `{ state: online ? (working ? "working" : "unavailable") : "paused",
 *    text: online ? (working ? FETCHING : ...) : "Offline." }`).
 *
 * @param {import("typescript").Node} node
 * @param {import("typescript").Expression} textInit
 * @param {import("typescript").Expression} stateInit
 * @param {import("typescript").SourceFile} tree
 * @returns {boolean}
 */
function matchesWorkingGuard(node, textInit, stateInit, tree) {
  if (staticString(stateInit) === "working") {
    return true;
  }
  /** @type {Array<{cond: string, branch: "true" | "false"}>} */
  const path = [];
  for (let at = node; at && at !== textInit; at = at.parent) {
    const parent = at.parent;
    if (ts.isConditionalExpression(parent)) {
      if (parent.whenTrue === at) {
        path.push({ cond: parent.condition.getText(tree), branch: "true" });
      } else if (parent.whenFalse === at) {
        path.push({ cond: parent.condition.getText(tree), branch: "false" });
      }
    }
  }
  path.reverse();
  let stateCursor = stateInit;
  for (const step of path) {
    while (ts.isParenthesizedExpression(stateCursor)) {
      stateCursor = stateCursor.expression;
    }
    if (!ts.isConditionalExpression(stateCursor)) {
      return false;
    }
    if (stateCursor.condition.getText(tree) !== step.cond) {
      return false;
    }
    stateCursor = step.branch === "true" ? stateCursor.whenTrue : stateCursor.whenFalse;
  }
  return staticString(stateCursor) === "working";
}

/**
 * Return the callee's simple identifier or method name, or `""`.
 * @param {import("typescript").CallExpression} call
 * @returns {string}
 */
function callName(call) {
  const callee = call.expression;
  if (ts.isIdentifier(callee)) {
    return callee.text;
  }
  if (ts.isPropertyAccessExpression(callee)) {
    return callee.name.text;
  }
  return "";
}

/**
 * Deterministic intra-file AST analysis classifying which string and template literals
 * flow exclusively into provably non-visual accessible-name, tooltip, or placeholder sinks.
 *
 * @param {import("typescript").SourceFile} tree
 */
function analyzeAccessibleSinks(tree) {
  /** @type {Map<import("typescript").Identifier, import("typescript").Node>} */
  const declOf = new Map();
  /** @type {Map<import("typescript").Node, import("typescript").Identifier[]>} */
  const refsByDecl = new Map();
  /** @type {Set<import("typescript").Node>} */
  const exportedDecls = new Set();
  /** @type {Set<import("typescript").Node>} */
  const srOnlyDecls = new Set();
  /** @type {Map<import("typescript").Node, import("typescript").FunctionLikeDeclarationBase>} */
  const declToFn = new Map();
  /** @type {Map<import("typescript").FunctionLikeDeclarationBase, import("typescript").ParameterDeclaration[]>} */
  const fnParams = new Map();
  /** @type {Set<import("typescript").Node>} */
  const varDecls = new Set();

  /** @param {import("typescript").Node} decl */
  function ensureRefList(decl) {
    let list = refsByDecl.get(decl);
    if (!list) {
      list = [];
      refsByDecl.set(decl, list);
    }
    return list;
  }

  /** @param {import("typescript").Statement} stmt */
  function hasExportModifier(stmt) {
    const mods = ts.canHaveModifiers(stmt) ? ts.getModifiers(stmt) : undefined;
    return Boolean(mods?.some((m) => m.kind === ts.SyntaxKind.ExportKeyword));
  }

  /** @typedef {{ map: Map<string, import("typescript").Node>, parent: ScopeNode | null }} ScopeNode */

  /**
   * @param {ScopeNode | null} scope
   * @param {string} name
   * @returns {import("typescript").Node | undefined}
   */
  function lookup(scope, name) {
    for (let cursor = scope; cursor !== null; cursor = cursor.parent) {
      const hit = cursor.map.get(name);
      if (hit !== undefined) {
        return hit;
      }
    }
    return undefined;
  }

  /**
   * @param {readonly import("typescript").Statement[]} statements
   * @param {ScopeNode} env
   * @param {ScopeNode} varEnv
   */
  function predeclare(statements, env, varEnv) {
    for (const stmt of statements) {
      if (ts.isVariableStatement(stmt)) {
        const isExported = hasExportModifier(stmt);
        const target = (stmt.declarationList.flags & ts.NodeFlags.BlockScoped) === 0 ? varEnv : env;
        for (const decl of stmt.declarationList.declarations) {
          bindPattern(decl.name, decl, target.map);
          if (ts.isIdentifier(decl.name)) {
            varDecls.add(decl);
            if (isExported) {
              exportedDecls.add(decl);
            }
            if (
              decl.initializer &&
              (ts.isArrowFunction(decl.initializer) || ts.isFunctionExpression(decl.initializer))
            ) {
              declToFn.set(decl, decl.initializer);
            }
          }
        }
      } else if (ts.isFunctionDeclaration(stmt) && stmt.name) {
        varEnv.map.set(stmt.name.text, stmt);
        env.map.set(stmt.name.text, stmt);
        declToFn.set(stmt, stmt);
        if (hasExportModifier(stmt)) {
          exportedDecls.add(stmt);
        }
      }
    }
  }

  /**
   * @param {import("typescript").Node} node
   * @param {ScopeNode} env
   * @param {ScopeNode} [varEnv]
   */
  function walkScope(node, env, varEnv = env) {
    if (ts.isSourceFile(node)) {
      /** @type {ScopeNode} */
      const inner = { map: new Map(), parent: env };
      predeclare(node.statements, inner, inner);
      ts.forEachChild(node, (child) => walkScope(child, inner, inner));
      return;
    }
    if (ts.isBlock(node)) {
      /** @type {ScopeNode} */
      const inner = { map: new Map(), parent: env };
      predeclare(node.statements, inner, varEnv);
      ts.forEachChild(node, (child) => walkScope(child, inner, varEnv));
      return;
    }
    if (ts.isCaseBlock(node)) {
      /** @type {ScopeNode} */
      const inner = { map: new Map(), parent: env };
      for (const clause of node.clauses) {
        predeclare(clause.statements, inner, varEnv);
      }
      ts.forEachChild(node, (child) => walkScope(child, inner, varEnv));
      return;
    }
    if (ts.isCatchClause(node)) {
      /** @type {ScopeNode} */
      const inner = { map: new Map(), parent: env };
      if (node.variableDeclaration) {
        bindPattern(node.variableDeclaration.name, node.variableDeclaration, inner.map);
      }
      walkScope(node.block, inner, varEnv);
      return;
    }
    if (ts.isForStatement(node) || ts.isForInStatement(node) || ts.isForOfStatement(node)) {
      /** @type {ScopeNode} */
      const inner = { map: new Map(), parent: env };
      if (node.initializer && ts.isVariableDeclarationList(node.initializer)) {
        const target = (node.initializer.flags & ts.NodeFlags.BlockScoped) === 0 ? varEnv : inner;
        for (const decl of node.initializer.declarations) {
          bindPattern(decl.name, decl, target.map);
        }
      }
      ts.forEachChild(node, (child) => walkScope(child, inner, varEnv));
      return;
    }
    if (ts.isFunctionLike(node)) {
      /** @type {ScopeNode} */
      const inner = { map: new Map(), parent: env };
      fnParams.set(node, [...node.parameters]);
      for (const param of node.parameters) {
        bindPattern(param.name, param, inner.map);
        if (param.initializer) {
          walkScope(param.initializer, inner, inner);
        }
      }
      if (node.body) {
        walkScope(node.body, inner, inner);
      }
      return;
    }
    if (ts.isExportSpecifier(node)) {
      const localName = (node.propertyName ?? node.name).text;
      const decl = lookup(env, localName);
      if (decl) {
        exportedDecls.add(decl);
      }
      return;
    }
    if (ts.isIdentifier(node)) {
      const parent = node.parent;
      const isDeclOrProp =
        parent &&
        ((ts.isVariableDeclaration(parent) && parent.name === node) ||
          (ts.isFunctionDeclaration(parent) && parent.name === node) ||
          (ts.isParameter(parent) && parent.name === node) ||
          (ts.isPropertyAccessExpression(parent) && parent.name === node) ||
          (ts.isPropertyAssignment(parent) && parent.name === node) ||
          (ts.isMethodDeclaration(parent) && parent.name === node) ||
          (ts.isPropertyDeclaration(parent) && parent.name === node) ||
          (ts.isBindingElement(parent) && (parent.propertyName === node || parent.name === node)) ||
          (ts.isLabeledStatement(parent) && parent.label === node));
      if (!isDeclOrProp) {
        const decl = lookup(env, node.text);
        if (decl) {
          declOf.set(node, decl);
          ensureRefList(decl).push(node);
        }
      }
      return;
    }
    ts.forEachChild(node, (child) => walkScope(child, env, varEnv));
  }

  walkScope(tree, { map: new Map(), parent: null });

  // Identify DOM element bindings explicitly marked `sr-only`, excluding any binding
  // whose class is ever cleared, toggled, or overwritten with a non-sr-only value.
  /** @type {Set<import("typescript").Node>} */
  const nonSrOnlyDecls = new Set();
  /** @param {import("typescript").Node} node */
  function findSrOnlyElements(node) {
    if (
      ts.isVariableDeclaration(node) &&
      ts.isIdentifier(node.name) &&
      node.initializer &&
      ts.isCallExpression(node.initializer) &&
      callName(node.initializer) === "h" &&
      objectHasSrOnlyClass(node.initializer.arguments[1])
    ) {
      srOnlyDecls.add(node);
    } else if (
      ts.isBinaryExpression(node) &&
      node.operatorToken.kind === ts.SyntaxKind.EqualsToken &&
      ts.isPropertyAccessExpression(node.left) &&
      node.left.name.text === "className" &&
      ts.isIdentifier(node.left.expression)
    ) {
      const decl = declOf.get(node.left.expression);
      if (decl) {
        const cls = staticString(node.right);
        if (cls !== null && SR_ONLY_RE.test(cls)) {
          srOnlyDecls.add(decl);
        } else {
          nonSrOnlyDecls.add(decl);
        }
      }
    } else if (ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression)) {
      const method = node.expression.name.text;
      if (
        ts.isPropertyAccessExpression(node.expression.expression) &&
        node.expression.expression.name.text === "classList" &&
        ts.isIdentifier(node.expression.expression.expression)
      ) {
        const decl = declOf.get(node.expression.expression.expression);
        if (decl) {
          if (method === "add" && node.arguments.some((arg) => staticString(arg) === "sr-only")) {
            srOnlyDecls.add(decl);
          } else if (
            (method === "remove" || method === "toggle") &&
            node.arguments.some((arg) => staticString(arg) === "sr-only")
          ) {
            nonSrOnlyDecls.add(decl);
          }
        }
      } else if (
        method === "setAttribute" &&
        ts.isIdentifier(node.expression.expression) &&
        staticString(node.arguments[0]) === "class"
      ) {
        const decl = declOf.get(node.expression.expression);
        if (decl) {
          const cls = staticString(node.arguments[1]);
          if (cls !== null && SR_ONLY_RE.test(cls)) {
            srOnlyDecls.add(decl);
          } else {
            nonSrOnlyDecls.add(decl);
          }
        }
      }
    }
    ts.forEachChild(node, findSrOnlyElements);
  }
  findSrOnlyElements(tree);
  for (const decl of nonSrOnlyDecls) {
    srOnlyDecls.delete(decl);
  }

  /** @type {Set<import("typescript").Node>} */
  const accessibleDecls = new Set();

  /**
   * Whether *node* flows directly into a provably non-visual accessible-name,
   * tooltip, placeholder, or already-proven-accessible binding/parameter sink.
   *
   * @param {import("typescript").Node} node
   * @returns {boolean}
   */
  function flowsToAccessibleSink(node) {
    /** @type {import("typescript").Node} */
    let current = node;
    while (current.parent) {
      const parent = current.parent;
      if (
        ts.isParenthesizedExpression(parent) ||
        ts.isAsExpression(parent) ||
        ts.isNonNullExpression(parent) ||
        ts.isTypeAssertionExpression(parent) ||
        ts.isTemplateSpan(parent) ||
        ts.isTemplateExpression(parent)
      ) {
        current = parent;
        continue;
      }
      if (ts.isConditionalExpression(parent) && parent.condition !== current) {
        current = parent;
        continue;
      }
      if (ts.isBinaryExpression(parent)) {
        const op = parent.operatorToken.kind;
        if (
          op === ts.SyntaxKind.BarBarToken ||
          op === ts.SyntaxKind.QuestionQuestionToken ||
          op === ts.SyntaxKind.AmpersandAmpersandToken ||
          op === ts.SyntaxKind.PlusToken
        ) {
          current = parent;
          continue;
        }
        if (op === ts.SyntaxKind.EqualsToken && parent.right === current) {
          // Assignment to an accessible property: `el.ariaLabel = ...`, `el.placeholder = ...`,
          // `el.dataset.tipText = ...`, or `srOnlyEl.textContent = ...`
          if (ts.isPropertyAccessExpression(parent.left)) {
            const prop = parent.left.name.text;
            if (prop === "ariaLabel" || prop === "placeholder") {
              return true;
            }
            if (
              prop === "tipText" &&
              ts.isPropertyAccessExpression(parent.left.expression) &&
              parent.left.expression.name.text === "dataset"
            ) {
              return true;
            }
            if (prop === "textContent" && ts.isIdentifier(parent.left.expression)) {
              const targetDecl = declOf.get(parent.left.expression);
              if (targetDecl && srOnlyDecls.has(targetDecl)) {
                return true;
              }
            }
          }
          // Assignment to an exclusively-accessible local variable.
          if (ts.isIdentifier(parent.left)) {
            const targetDecl = declOf.get(parent.left);
            if (targetDecl && accessibleDecls.has(targetDecl)) {
              return true;
            }
          }
          return false;
        }
        return false;
      }
      if (ts.isVariableDeclaration(parent) && parent.initializer === current) {
        return accessibleDecls.has(parent);
      }
      if (ts.isShorthandPropertyAssignment(parent) && parent.name === current) {
        return ACCESSIBLE_PROPS.has(parent.name.text);
      }
      if (ts.isPropertyAssignment(parent) && parent.initializer === current) {
        const propName = staticPropertyName(parent.name);
        if (propName !== null && ACCESSIBLE_PROPS.has(propName)) {
          return true;
        }
        // `h("input" | "textarea", { placeholder: <expr> })`
        if (
          propName === "placeholder" &&
          ts.isObjectLiteralExpression(parent.parent) &&
          ts.isCallExpression(parent.parent.parent) &&
          callName(parent.parent.parent) === "h" &&
          parent.parent.parent.arguments[1] === parent.parent
        ) {
          const tag = staticString(parent.parent.parent.arguments[0]);
          if (tag !== null && PLACEHOLDER_ELEMENT_TAGS.has(tag.toLowerCase())) {
            return true;
          }
        }
        // `renderIndexProgress(container, { label: <expr>, ... })`,
        // `createTallyProgress(host, { label: <expr>, ... })`, and
        // `mountInfiniteScrollSentinel(host, { label: <expr>, ... })`, which forward
        // `label` strictly to `aria-label` (never visible).
        if (
          propName === "label" &&
          ts.isObjectLiteralExpression(parent.parent) &&
          ts.isCallExpression(parent.parent.parent) &&
          (callName(parent.parent.parent) === "renderIndexProgress" ||
            callName(parent.parent.parent) === "createTallyProgress" ||
            callName(parent.parent.parent) === "mountInfiniteScrollSentinel") &&
          parent.parent.parent.arguments[1] === parent.parent
        ) {
          return true;
        }
        // `mountOperationalStatus` working model: `{ state: "working", text: <expr> }`
        if (propName === "text" && ts.isObjectLiteralExpression(parent.parent)) {
          const stateProp = parent.parent.properties.find(
            (p) => ts.isPropertyAssignment(p) && staticPropertyName(p.name) === "state",
          );
          if (
            stateProp &&
            ts.isPropertyAssignment(stateProp) &&
            matchesWorkingGuard(node, parent.initializer, stateProp.initializer, tree)
          ) {
            return true;
          }
        }
        return false;
      }
      if (ts.isArrayLiteralExpression(parent)) {
        // `h("span", { class: "sr-only" }, [<expr>])`
        if (
          ts.isCallExpression(parent.parent) &&
          callName(parent.parent) === "h" &&
          parent.parent.arguments[2] === parent &&
          objectHasSrOnlyClass(parent.parent.arguments[1])
        ) {
          return true;
        }
        return false;
      }
      if (ts.isCallExpression(parent)) {
        const argIndex = parent.arguments.indexOf(
          /** @type {import("typescript").Expression} */ (current),
        );
        if (argIndex < 0) {
          return false;
        }
        const name = callName(parent);
        if (name === "setAttribute" && argIndex === 1) {
          const attr = staticString(parent.arguments[0]);
          return attr !== null && ACCESSIBLE_ATTRS.has(attr);
        }
        if (name === "createLoadingProgress" && argIndex === 1) {
          return true;
        }
        // Same-file helper whose parameter at `argIndex` flows exclusively to accessible sinks.
        if (ts.isIdentifier(parent.expression)) {
          const calleeDecl = declOf.get(parent.expression);
          const fn = calleeDecl ? declToFn.get(calleeDecl) : undefined;
          const params = fn ? fnParams.get(fn) : undefined;
          const param = params?.[argIndex];
          if (param && !param.dotDotDotToken && accessibleDecls.has(param)) {
            return true;
          }
        }
        return false;
      }
      return false;
    }
    return false;
  }

  /**
   * Whether identifier *ref* is a non-reading LHS of an assignment (`x = ...`).
   * @param {import("typescript").Identifier} ref
   */
  function isAssignmentLhs(ref) {
    return (
      Boolean(ref.parent) &&
      ts.isBinaryExpression(ref.parent) &&
      ref.parent.operatorToken.kind === ts.SyntaxKind.EqualsToken &&
      ref.parent.left === ref
    );
  }

  // Fixed-point propagation: a non-exported local variable or helper parameter is
  // proven exclusively accessible iff it has at least one read and every read flows
  // exclusively into an accessible sink (or is a comparison/truthiness guard like
  // `if (label)` or `label !== prev`).
  const candidateDecls = [
    ...[...varDecls].filter((d) => !exportedDecls.has(d) && !declToFn.has(d)),
    ...[...fnParams.values()].flat().filter((p) => ts.isIdentifier(p.name) && !p.dotDotDotToken),
  ];

  /** @param {import("typescript").Identifier} ref */
  function isPureGuardRead(ref) {
    const parent = ref.parent;
    if (!parent) {
      return false;
    }
    if (ts.isPrefixUnaryExpression(parent) && parent.operator === ts.SyntaxKind.ExclamationToken) {
      return true;
    }
    if (ts.isIfStatement(parent) && parent.expression === ref) {
      return true;
    }
    if (ts.isConditionalExpression(parent) && parent.condition === ref) {
      return true;
    }
    if (
      ts.isBinaryExpression(parent) &&
      (COMPARISON.has(parent.operatorToken.kind) ||
        (parent.operatorToken.kind === ts.SyntaxKind.AmpersandAmpersandToken &&
          parent.left === ref))
    ) {
      return true;
    }
    return false;
  }

  for (let iteration = 0; iteration < 16; iteration += 1) {
    let changed = false;
    for (const decl of candidateDecls) {
      if (accessibleDecls.has(decl)) {
        continue;
      }
      const refs = refsByDecl.get(decl) ?? [];
      const reads = refs.filter((ref) => !isAssignmentLhs(ref));
      const valueReads = reads.filter((ref) => !isPureGuardRead(ref));
      if (valueReads.length === 0) {
        continue;
      }
      if (valueReads.every((ref) => flowsToAccessibleSink(ref))) {
        accessibleDecls.add(decl);
        changed = true;
      }
    }
    if (!changed) {
      break;
    }
  }

  return {
    /** @param {import("typescript").Node} node */
    sinkOf(node) {
      return flowsToAccessibleSink(node) ? "accessible" : "visible";
    },
  };
}

/**
 * @param {string} file
 * @param {object[]} records
 */
function collect(file, records) {
  const source = readFileSync(file, "utf8");
  const tree = ts.createSourceFile(file, source, ts.ScriptTarget.Latest, true, ts.ScriptKind.JS);
  /** @type {Array<Map<string, boolean>>} */
  const scopes = [new Map()];
  const activeBindings = () => {
    /** @type {Set<string>} */
    const set = new Set();
    /** @type {Set<string>} */
    const seen = new Set();
    for (let i = scopes.length - 1; i >= 0; i -= 1) {
      for (const [name, flag] of scopes[i]) {
        if (!seen.has(name)) {
          seen.add(name);
          if (flag) {
            set.add(name);
          }
        }
      }
    }
    return set;
  };
  const createsScope = (/** @type {import("typescript").Node} */ node) =>
    ts.isBlock(node) ||
    ts.isFunctionLike(node) ||
    ts.isForStatement(node) ||
    ts.isCatchClause(node);
  const exceptions = analyzeExceptions(tree);
  const accessibleSinks = analyzeAccessibleSinks(tree);
  const lineOf = (/** @type {import("typescript").Node} */ node) =>
    tree.getLineAndCharacterOfPosition(node.getStart(tree)).line + 1;

  /** @param {import("typescript").Node} node */
  function visit(node) {
    const pushed = createsScope(node);
    if (pushed) {
      scopes.push(new Map());
    }
    const refreshBindings = activeBindings();
    if (ts.isVariableDeclaration(node) && ts.isIdentifier(node.name)) {
      const bound = Boolean(
        node.initializer && isRefreshStampExpr(node.initializer, refreshBindings),
      );
      scopes[scopes.length - 1].set(node.name.text, bound);
    } else if (
      ts.isBinaryExpression(node) &&
      node.operatorToken.kind === ts.SyntaxKind.EqualsToken &&
      ts.isIdentifier(node.left)
    ) {
      scopes[scopes.length - 1].set(
        node.left.text,
        isRefreshStampExpr(node.right, refreshBindings),
      );
    }
    if (
      ts.isPropertyAccessExpression(node) &&
      node.name.text === "message" &&
      isRefreshStampExpr(node.expression, refreshBindings)
    ) {
      records.push({
        file,
        line: lineOf(node),
        kind: "refresh-message",
        text: node.getText(tree),
        expressions: [],
        context: contextOf(node),
        functions: functionsAround(node),
        callee: "",
        caught: false,
        exception: false,
      });
    } else if (
      ts.isElementAccessExpression(node) &&
      ts.isStringLiteral(node.argumentExpression) &&
      node.argumentExpression.text === "message" &&
      isRefreshStampExpr(node.expression, refreshBindings)
    ) {
      records.push({
        file,
        line: lineOf(node),
        kind: "refresh-message",
        text: node.getText(tree),
        expressions: [],
        context: contextOf(node),
        functions: functionsAround(node),
        callee: "",
        caught: false,
        exception: false,
      });
    } else if (
      ts.isVariableDeclaration(node) &&
      ts.isObjectBindingPattern(node.name) &&
      node.initializer &&
      isRefreshStampExpr(node.initializer, refreshBindings)
    ) {
      for (const element of node.name.elements) {
        const key = element.propertyName ?? element.name;
        if (ts.isIdentifier(key) && key.text === "message") {
          records.push({
            file,
            line: lineOf(element),
            kind: "refresh-message",
            text: node.getText(tree),
            expressions: [],
            context: contextOf(element),
            functions: functionsAround(element),
            callee: "",
            caught: false,
            exception: false,
          });
        }
      }
    } else if (
      ts.isVariableDeclaration(node) &&
      ts.isObjectBindingPattern(node.name) &&
      node.initializer &&
      exceptions.exprIsException(node.initializer)
    ) {
      const caught = exceptions.exprIsCaught(node.initializer);
      for (const element of node.name.elements) {
        const key = element.propertyName ?? element.name;
        if (ts.isIdentifier(key) && (key.text === "message" || key.text === "stack")) {
          records.push({
            file,
            line: lineOf(element),
            kind: "access",
            text: node.getText(tree),
            expressions: [],
            context: contextOf(element),
            functions: functionsAround(element),
            callee: "",
            caught,
            exception: true,
          });
        }
      }
    }
    if (ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node)) {
      records.push({
        file,
        line: lineOf(node),
        kind: ts.isStringLiteral(node) ? "string" : "template",
        text: node.text,
        expressions: [],
        context: contextOf(node),
        functions: functionsAround(node),
        callee: calleeOf(node),
        caught: false,
        exception: false,
        sink: accessibleSinks.sinkOf(node),
      });
    } else if (ts.isTemplateExpression(node)) {
      const expressions = node.templateSpans.map((span) => span.expression.getText(tree));
      const text =
        node.head.text + node.templateSpans.map((span) => `\${…}${span.literal.text}`).join("");
      records.push({
        file,
        line: lineOf(node),
        kind: "template",
        text,
        expressions,
        context: contextOf(node),
        functions: functionsAround(node),
        callee: calleeOf(node),
        caught: false,
        exception: false,
        sink: accessibleSinks.sinkOf(node),
      });
    } else if (
      ts.isIdentifier(node) &&
      isWrittenAsText(node) &&
      (exceptions.exprIsCaught(node) || exceptions.exprIsException(node))
    ) {
      const caught = exceptions.exprIsCaught(node);
      records.push({
        file,
        line: lineOf(node),
        kind: "caught-value",
        text: ts.isTemplateSpan(node.parent) ? `\${${node.text}}` : node.parent.getText(tree),
        expressions: [],
        context: contextOf(node),
        functions: functionsAround(node),
        callee: "",
        caught,
        exception: true,
      });
    } else if (
      ts.isPropertyAccessExpression(node) &&
      (node.name.text === "message" || node.name.text === "stack")
    ) {
      const caught = exceptions.exprIsCaught(node.expression);
      const exception = caught || exceptions.exprIsException(node.expression);
      records.push({
        file,
        line: lineOf(node),
        kind: "access",
        text: node.getText(tree),
        expressions: [],
        context: contextOf(node),
        functions: functionsAround(node),
        callee: "",
        caught,
        exception,
      });
    } else if (ts.isCallExpression(node)) {
      const callee = node.expression;
      const name = ts.isIdentifier(callee)
        ? callee.text
        : ts.isPropertyAccessExpression(callee)
          ? callee.name.text
          : "";
      const [argument] = node.arguments;
      if (name === "String" && argument && ts.isIdentifier(argument)) {
        const caught = exceptions.exprIsCaught(argument);
        const exception = caught || exceptions.exprIsException(argument);
        records.push({
          file,
          line: lineOf(node),
          kind: "stringified",
          text: node.getText(tree),
          expressions: [],
          context: contextOf(node),
          functions: functionsAround(node),
          callee: "",
          caught,
          exception,
        });
      } else if (name === "shortCommit") {
        records.push({
          file,
          line: lineOf(node),
          kind: "call",
          text: node.getText(tree),
          expressions: [],
          context: contextOf(node),
          functions: functionsAround(node),
          callee: name,
          caught: false,
          exception: false,
        });
      }
    }
    ts.forEachChild(node, visit);
    if (pushed) {
      scopes.pop();
    }
  }

  visit(tree);
}

const records = [];
for (const file of process.argv.slice(2)) {
  collect(file, records);
}
process.stdout.write(JSON.stringify(records));
