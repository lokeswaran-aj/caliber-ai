"use client";

import { InlineSpinner } from "@/components/inline-spinner";
import { clearCachedAuthToken } from "@/lib/api-client";
import { authClient } from "@/lib/auth-client";
import {
  Alert,
  Button,
  Description,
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

const MIN_PASSWORD_LENGTH = 8;

const signUpSchema = z.object({
  name: z.string().trim().min(1, "Enter your full name."),
  email: z.string().trim().pipe(z.email("Enter a valid email address.")),
  password: z
    .string()
    .min(
      MIN_PASSWORD_LENGTH,
      `Password must be at least ${MIN_PASSWORD_LENGTH} characters.`,
    ),
});

type SignUpValues = z.infer<typeof signUpSchema>;

export function SignUpForm() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [isRedirecting, startTransition] = useTransition();
  const [showPassword, setShowPassword] = useState(false);

  const {
    control,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<SignUpValues>({
    resolver: zodResolver(signUpSchema),
    defaultValues: { name: "", email: "", password: "" },
  });

  const isPending = isSubmitting || isRedirecting;

  async function onSubmit(values: SignUpValues) {
    try {
      const { error } = await authClient.signUp.email(values);

      if (error) {
        setError("root", {
          message:
            error.message ?? "Could not create your account. Please try again.",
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
            <Alert.Title>Account creation failed</Alert.Title>
            <Alert.Description>{errors.root.message}</Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}

      <Controller
        control={control}
        name="name"
        render={({ field, fieldState }) => (
          <TextField
            isRequired
            isInvalid={fieldState.invalid}
            name={field.name}
            value={field.value}
            variant="secondary"
            onBlur={field.onBlur}
            onChange={field.onChange}
          >
            <Label>Full name</Label>
            <Input
              ref={field.ref}
              autoComplete="name"
              placeholder="Alex Rivera"
            />
            {fieldState.error ? (
              <FieldError>{fieldState.error.message}</FieldError>
            ) : null}
          </TextField>
        )}
      />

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
                autoComplete="new-password"
                placeholder="Create a password"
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
            <Description>
              Minimum {MIN_PASSWORD_LENGTH} characters.
            </Description>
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
            {pending ? "Creating account…" : "Create account"}
          </>
        )}
      </Button>
    </Form>
  );
}
