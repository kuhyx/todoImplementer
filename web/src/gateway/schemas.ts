/** Zod mirror of contracts/gateway.schema.json: the OmniRoute reconnect panel (T2636), checked at the fetch boundary. */
import { z } from "zod";

import { providerState } from "@/lib/schemas-free";

export const connection = z.strictObject({
  auth: z.string().min(1),
  error: z.string().max(200),
  id: z.string().regex(/^[\w\-]{0,64}$/v),
  keyPage: z.string().startsWith("https://"),
  name: z.string(),
  provider: z.string(),
  signIn: z.boolean(),
  state: providerState,
  status: z.string(),
  tested: z.number().nullable(),
  until: z.number().nullable(),
});

export const connectionList = z.strictObject({ connections: z.array(connection), dashboard: z.string(), ok: z.literal(true) });
export const result = z.strictObject({ connection, ok: z.literal(true) });
/** One device-code sign-in (T2639): waiting with the approve URL and code, or how it ended. */
export const signin = z.strictObject({
  code: z.string().max(200),
  connection: connection.nullable(),
  expires: z.number().nullable(),
  message: z.string(),
  state: z.enum(["waiting", "done", "denied", "expired", "none"]),
  url: z.string(),
});
export const signinResult = z.strictObject({ ok: z.literal(true), signin });
/** Every refusal of the panel's API (the common error shape, upstream_unavailable included). */
export const failure = z.strictObject({ error: z.strictObject({ code: z.string(), message: z.string().min(1) }), ok: z.literal(false) });

export type Connection = z.infer<typeof connection>;
export type ConnectionList = z.infer<typeof connectionList>;
export type Signin = z.infer<typeof signin>;
