"use client";

import { authClient } from "@/lib/auth-client";
import {
  Alert,
  Button,
  FieldError,
  Form,
  Input,
  Label,
  Spinner,
  TextField,
} from "@heroui/react";
import { zodResolver } from "@hookform/resolvers/zod";
import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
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
  const [isRedirecting, setIsRedirecting] = useState(false);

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

      queryClient.clear();
      setIsRedirecting(true);
      router.push("/dashboard");
      router.refresh();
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
            isDisabled={isPending}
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
            isDisabled={isPending}
            isInvalid={fieldState.invalid}
            name={field.name}
            type="password"
            value={field.value}
            variant="secondary"
            onBlur={field.onBlur}
            onChange={field.onChange}
          >
            <Label>Password</Label>
            <Input
              ref={field.ref}
              autoComplete="current-password"
              placeholder="Enter your password"
            />
            {fieldState.error ? (
              <FieldError>{fieldState.error.message}</FieldError>
            ) : null}
          </TextField>
        )}
      />

      <Button type="submit" fullWidth isPending={isPending} className="mt-1">
        {({ isPending: pending }) => (
          <>
            {pending ? <Spinner color="current" size="sm" /> : null}
            {pending ? "Signing in..." : "Sign in"}
          </>
        )}
      </Button>
    </Form>
  );
}
