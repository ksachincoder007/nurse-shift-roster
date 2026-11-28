import { engineErrorResponse, runEngine } from "@/lib/engine";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

type ValidateBody = {
  assignments?: unknown;
  constraints?: Record<string, unknown> | null;
};

export async function POST(request: Request) {
  try {
    let body: ValidateBody = {};
    try {
      body = (await request.json()) as ValidateBody;
    } catch {
      return Response.json({ error: "invalid JSON body" }, { status: 400 });
    }
    if (!Array.isArray(body.assignments)) {
      return Response.json(
        { error: "assignments must be a list of {post, nurse} objects" },
        { status: 400 },
      );
    }
    const payload = await runEngine<Record<string, unknown>>(
      ["validate", "--input", "-"],
      {
        input: {
          assignments: body.assignments,
          constraints:
            body.constraints && typeof body.constraints === "object"
              ? body.constraints
              : undefined,
        },
        timeoutMs: 60_000,
      },
    );
    return Response.json(payload);
  } catch (error) {
    return engineErrorResponse(error);
  }
}
