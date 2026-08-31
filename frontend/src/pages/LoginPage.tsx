import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link, useNavigate } from "react-router-dom";
import { z } from "zod";
import { AuthShell } from "../components/AuthShell";
import { Button } from "../components/ui/Button";
import { Input } from "../components/ui/Input";
import { extractErrorMessage } from "../lib/apiClient";
import { authApi } from "../lib/authApi";
import { useAuthStore } from "../stores/authStore";

const schema = z.object({
  email: z.string().email("Enter a valid email"),
  password: z.string().min(1, "Enter your password"),
});

type FormValues = z.infer<typeof schema>;

export function LoginPage() {
  const navigate = useNavigate();
  const setSession = useAuthStore((s) => s.setSession);
  const setUser = useAuthStore((s) => s.setUser);
  const [serverError, setServerError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ resolver: zodResolver(schema) });

  const onSubmit = async (values: FormValues) => {
    setServerError(null);
    try {
      const tokens = await authApi.login(values);
      setSession({ accessToken: tokens.access_token, refreshToken: tokens.refresh_token });
      const user = await authApi.me();
      setUser(user);
      navigate("/dashboard");
    } catch (error) {
      setServerError(extractErrorMessage(error, "Invalid email or password."));
    }
  };

  return (
    <AuthShell title="Log in to QueryPilot">
      <form className="mt-6 flex flex-col gap-4" onSubmit={handleSubmit(onSubmit)}>
        <Input label="Email" type="email" id="email" placeholder="you@company.com" {...register("email")} error={errors.email?.message} />
        <div>
          <Input label="Password" type="password" id="password" {...register("password")} error={errors.password?.message} />
          <Link to="/forgot-password" className="mt-1.5 inline-block text-xs text-ink-400 hover:text-brand-400">
            Forgot password?
          </Link>
        </div>
        {serverError && <p className="text-sm text-red-400">{serverError}</p>}
        <Button type="submit" loading={isSubmitting} className="mt-2 w-full">
          Log in
        </Button>
      </form>
      <p className="mt-6 text-center text-sm text-ink-400">
        Don't have an account?{" "}
        <Link to="/signup" className="font-medium text-brand-400 hover:text-brand-300">
          Start free trial
        </Link>
      </p>
    </AuthShell>
  );
}
