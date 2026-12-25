// What Supabase does with every call: the function starts apart, with the limits of the
// free plan (256 MB, 2 seconds of computing, 150 of waiting).
// deno-lint-ignore-file no-explicit-any
Deno.serve(async (request) => {
  const worker = await (globalThis as any).EdgeRuntime.userWorkers.create({
    servicePath: "/work/painter", memoryLimitMb: 256, workerTimeoutMs: 150_000,
    cpuTimeSoftLimitMs: 1_000, cpuTimeHardLimitMs: 2_000, envVars: Object.entries(Deno.env.toObject()),
  });
  return await worker.fetch(request);
});
