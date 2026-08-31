import { zodResolver } from "@hookform/resolvers/zod";
import { CheckCircle2 } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link } from "react-router-dom";
import { z } from "zod";
import { AuthShell } from "../components/AuthShell";
import { Button } from "../components/ui/Button";
import { Input } from "../components/ui/Input";
import { authApi } from "../lib/authApi";

const schema = z.object({ email: z.string().email("Enter a valid email") });
type FormValues = z.infer<typeof schema>;

export function ForgotPasswordPage() {
  const [sent, setSent] = useState(false);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ resolver: zodResolver(schema) });

  const onSubmit = async (values: FormValues) => {
    await authApi.forgotPassword(values.email);
    setSent(true);
  };

  return (
    <AuthShell title="Reset your password">
      {sent ? (
        <div className="mt-6 flex items-start gap-2.5 rounded-md border border-brand-500/30 bg-brand-500/10 p-3 text-sm text-brand-300">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
          <span>If an account exists for that email, we've sent a reset link.</span>
        </div>
      ) : (
        <form className="mt-6 flex flex-col gap-4" onSubmit={handleSubmit(onSubmit)}>
          <Input label="Email" type="email" id="email" {...register("email")} error={errors.email?.message} />
          <Button type="submit" loading={isSubmitting} className="w-full">
            Send reset link
          </Button>
        </form>
      )}
      <p className="mt-6 text-center text-sm text-ink-400">
        <Link to="/login" className="font-medium text-brand-400 hover:text-brand-300">
          Back to log in
        </Link>
      </p>
    </AuthShell>
  );
}
