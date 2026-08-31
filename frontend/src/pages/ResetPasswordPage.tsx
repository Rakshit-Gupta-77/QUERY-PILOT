import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { z } from "zod";
import { AuthShell } from "../components/AuthShell";
import { Button } from "../components/ui/Button";
import { Input } from "../components/ui/Input";
import { extractErrorMessage } from "../lib/apiClient";
import { authApi } from "../lib/authApi";

const schema = z.object({ new_password: z.string().min(8, "At least 8 characters") });
type FormValues = z.infer<typeof schema>;

export function ResetPasswordPage() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") ?? "";
  const navigate = useNavigate();
  const [serverError, setServerError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ resolver: zodResolver(schema) });

  const onSubmit = async (values: FormValues) => {
    setServerError(null);
    try {
      await authApi.resetPassword({ token, new_password: values.new_password });
      navigate("/login");
    } catch (error) {
      setServerError(extractErrorMessage(error, "This reset link is invalid or has expired."));
    }
  };

  if (!token) {
    return (
      <AuthShell title="Missing reset token">
        <p className="mt-4 text-sm text-red-400">This link is missing its reset token.</p>
        <Link to="/forgot-password" className="mt-4 inline-block text-sm font-medium text-brand-400 hover:text-brand-300">
          Request a new link
        </Link>
      </AuthShell>
    );
  }

  return (
    <AuthShell title="Choose a new password">
      <form className="mt-6 flex flex-col gap-4" onSubmit={handleSubmit(onSubmit)}>
        <Input label="New password" type="password" id="new_password" {...register("new_password")} error={errors.new_password?.message} />
        {serverError && <p className="text-sm text-red-400">{serverError}</p>}
        <Button type="submit" loading={isSubmitting} className="w-full">
          Reset password
        </Button>
      </form>
    </AuthShell>
  );
}
