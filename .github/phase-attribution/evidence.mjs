export function errorText(error) {
  return String(error?.stack ?? error);
}

// The shared promise makes a failed stop just as final as a successful stop.
export function createEvidenceFinalizer(row, steps, persist) {
  let completion;
  return () => {
    completion ??= (async () => {
      const report = row.startup_finalization = { completed: [], skipped: [], errors: [] };
      for (const [name, collect] of steps) {
        try {
          const value = await collect();
          if (value === undefined) report.skipped.push(name);
          else { row[name] = value; report.completed.push(name); }
        } catch (error) {
          report.errors.push({ operation: name, error: errorText(error) });
        }
        try { persist(); }
        catch (error) { report.errors.push({ operation: "persist", error: errorText(error) }); }
      }
      return report;
    })();
    return completion;
  };
}

// The attempt belongs to the output row before the action starts. Even when the
// action fails, try to export timing and persist every response already received.
export async function retainAttempt(attempt, action, collect, persist) {
  let failure;
  try { await action(); }
  catch (error) { failure = error; attempt.error = errorText(error); }
  try { await collect(); }
  catch (error) {
    attempt.timing_export_error = errorText(error);
    failure ??= error;
  }
  attempt.completed = failure === undefined;
  try { persist(); }
  catch (error) { attempt.persistence_error = errorText(error); failure ??= error; }
  if (failure !== undefined) throw failure;
  return attempt;
}
