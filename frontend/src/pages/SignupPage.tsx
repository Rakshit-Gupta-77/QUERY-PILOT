import { zodResolver } from "@hookform/resolvers/zod";
import { CheckCircle2 } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router-dom";
import { z } from "zod";
import { AuthShell } from "../components/AuthShell";
import { Button } from "../components/ui/Button";
import { Input } from "../components/ui/Input";
import { authApi } from "../lib/authApi";
import { extractErrorMessage } from "../lib/apiClient";

const schema = z.object({
  full_name: z.string().min(1, "Enter your name"),
  workspace_name: z.string().min(1, "Enter a workspace name"),
  email: z.string().email("Enter a valid email"),
  password: z
    .string()
    .min(8, "At least 8 characters")
    .refine((v) => !/^[a-zA-Z]*$/.test(v) && !/^\d*$/.test(v), "Mix letters and numbers"),
});

type FormValues = z.infer<typeof schema>;

export function SignupPage() {
  const navigate = useNavigate();
  const [serverError, setServerError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ resolver: zodResolver(schema) });

  const onSubmit = async (values: FormValues) => {
    setServerError(null);
    try {
      await authApi.signup(values);
      setDone(true);
      setTimeout(() => navigate("/login"), 2000);
    } catch (error) {
      setServerError(extractErrorMessage(error, "Could not create your account."));
    }
  };

  return (
    <AuthShell title="Start your 14-day free trial" subtitle="No credit card required.">
      {done ? (
        <div className="mt-6 flex items-start gap-2.5 rounded-md border border-brand-500/30 bg-brand-500/10 p-3 text-sm text-brand-300">
          <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
          <span>Account created. Check your email to verify, then log in.</span>
        </div>
      ) : (
        <form className="mt-6 flex flex-col gap-4" onSubmit={handleSubmit(onSubmit)}>
          <Input label="Full name" id="full_name" placeholder="Ada Lovelace" {...register("full_name")} error={errors.full_name?.message} />
          <Input
            label="Workspace name"
            id="workspace_name"
            placeholder="Acme Corp"
            {...register("workspace_name")}
            error={errors.workspace_name?.message}
          />
          <Input label="Email" type="email" id="email" placeholder="you@company.com" {...register("email")} error={errors.email?.message} />
          <Input label="Password" type="password" id="password" {...register("password")} error={errors.password?.message} />
          {serverError && <p className="text-sm text-red-400">{serverError}</p>}
          <Button type="submit" loading={isSubmitting} className="mt-2 w-full">
            Create account
          </Button>
        </form>
      )}

      <p className="mt-6 text-center text-sm text-ink-400">
        Already have an account?{" "}
        <Link to="/login" className="font-medium text-brand-400 hover:text-brand-300">
          Log in
        </Link>
      </p>
    </AuthShell>
  );
}
