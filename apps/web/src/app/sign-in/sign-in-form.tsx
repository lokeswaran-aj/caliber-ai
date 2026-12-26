"use client";

import { InlineSpinner } from "@/components/inline-spinner";
import { clearCachedAuthToken } from "@/lib/api-client";
import { authClient } from "@/lib/auth-client";
import {
  Alert,
  Button,
  FieldError,
  Form,
  Input,
  Label,
  TextField,
} from "@heroui/react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";
import { Controller, useForm } from "react-hook-form";
import { z } from "zod";

const signInSchema = z.object({
  email: z.string().trim().pipe(z.email("Enter a valid email address.")),
  password: z.string().min(1, "Enter your password."),
});

type SignInValues = z.infer<typeof signInSchema>;

export function SignInForm() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [isRedirecting, startTransition] = useTransition();
  const [showPassword, setShowPassword] = useState(false);

  const {
    control,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<SignInValues>({
    resolver: zodResolver(signInSchema),
    defaultValues: { email: "", password: "" },
  });

  const isPending = isSubmitting || isRedirecting;

  async function onSubmit(values: SignInValues) {
    try {
      const { error } = await authClient.signIn.email(values);

      if (error) {
        setError("root", {
          message: error.message ?? "Could not sign in. Please try again.",
        });
        return;
      }

      clearCachedAuthToken();
      queryClient.clear();
      startTransition(() => {
        router.push("/dashboard");
        router.refresh();
      });
    } catch {
      setError("root", {
        message: "Unable to reach the authentication server. Try again.",
      });
    }
  }

  return (
    <Form
      method="post"
      validationBehavior="aria"
      className="flex flex-col gap-4"
      onSubmit={handleSubmit(onSubmit)}
    >
      {errors.root?.message ? (
        <Alert status="danger" role="alert">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>Sign in failed</Alert.Title>
            <Alert.Description>{errors.root.message}</Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}

      <Controller
        control={control}
        name="email"
        render={({ field, fieldState }) => (
          <TextField
            isRequired
            isInvalid={fieldState.invalid}
            name={field.name}
            type="email"
            value={field.value}
            variant="secondary"
            onBlur={field.onBlur}
            onChange={field.onChange}
          >
            <Label>Email</Label>
            <Input
              ref={field.ref}
              autoComplete="email"
              spellCheck={false}
              placeholder="you@company.com"
            />
            {fieldState.error ? (
              <FieldError>{fieldState.error.message}</FieldError>
            ) : null}
          </TextField>
        )}
      />

      <Controller
        control={control}
        name="password"
        render={({ field, fieldState }) => (
          <TextField
            isRequired
            isInvalid={fieldState.invalid}
            name={field.name}
            type={showPassword ? "text" : "password"}
            value={field.value}
            variant="secondary"
            onBlur={field.onBlur}
            onChange={field.onChange}
          >
            <Label>Password</Label>
            <div className="relative">
              <Input
                ref={field.ref}
                autoComplete="current-password"
                placeholder="Enter your password"
                className="w-full pr-14"
              />
              <button
                type="button"
                aria-label={showPassword ? "Hide password" : "Show password"}
                onClick={() => setShowPassword((prev) => !prev)}
                className="absolute inset-y-1 right-1.5 inline-flex items-center rounded-md px-2 text-xs font-medium text-muted transition-colors hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus"
              >
                {showPassword ? "Hide" : "Show"}
              </button>
            </div>
            {fieldState.error ? (
              <FieldError>{fieldState.error.message}</FieldError>
            ) : null}
          </TextField>
        )}
      />

      <Button
        type="submit"
        fullWidth
        isPending={isPending}
        className="mt-1 rounded-lg"
      >
        {({ isPending: pending }) => (
          <>
            {pending ? <InlineSpinner /> : null}
            {pending ? "Signing in…" : "Sign in"}
          </>
        )}
      </Button>
    </Form>
  );
}
