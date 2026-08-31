import { CheckCircle2, Loader2, XCircle } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { AuthShell } from "../components/AuthShell";
import { extractErrorMessage } from "../lib/apiClient";
import { authApi } from "../lib/authApi";

export function VerifyEmailPage() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") ?? "";
  const [status, setStatus] = useState<"pending" | "success" | "error">("pending");
  const [message, setMessage] = useState("");

  useEffect(() => {
    if (!token) {
      setStatus("error");
      setMessage("Missing verification token.");
      return;
    }
    authApi
      .verifyEmail(token)
      .then(() => setStatus("success"))
      .catch((error) => {
        setStatus("error");
        setMessage(extractErrorMessage(error, "This verification link is invalid or has expired."));
      });
  }, [token]);

  return (
    <AuthShell title="Email verification">
      <div className="mt-6 flex flex-col items-center gap-3 text-center">
        {status === "pending" && (
          <>
            <Loader2 className="h-5 w-5 animate-spin text-ink-400" />
            <p className="text-sm text-ink-400">Verifying your email...</p>
          </>
        )}
        {status === "success" && (
          <>
            <CheckCircle2 className="h-6 w-6 text-brand-400" />
            <p className="text-sm text-brand-300">Your email has been verified.</p>
          </>
        )}
        {status === "error" && (
          <>
            <XCircle className="h-6 w-6 text-red-400" />
            <p className="text-sm text-red-400">{message}</p>
          </>
        )}
      </div>
      <p className="mt-6 text-center text-sm">
        <Link to="/login" className="font-medium text-brand-400 hover:text-brand-300">
          Back to log in
        </Link>
      </p>
    </AuthShell>
  );
}
