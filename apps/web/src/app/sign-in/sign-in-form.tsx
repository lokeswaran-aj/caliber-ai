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
import { useRouter } from "next/navigation";
import { type FormEvent, useState } from "react";

interface FieldErrors {
  email?: string;
  password?: string;
}

export function SignInForm() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);

    const trimmedEmail = email.trim();
    const nextErrors: FieldErrors = {};

    if (!trimmedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      nextErrors.email = "Enter a valid email address.";
    }
    if (!password) {
      nextErrors.password = "Enter your password.";
    }

    if (Object.keys(nextErrors).length > 0) {
      setFieldErrors(nextErrors);
      return;
    }

    setFieldErrors({});
    setIsSubmitting(true);

    try {
      const { error } = await authClient.signIn.email({
        email: trimmedEmail,
        password,
      });

      if (error) {
        setFormError(error.message ?? "Could not sign in. Please try again.");
        setIsSubmitting(false);
        return;
      }

      router.push("/dashboard");
      router.refresh();
    } catch {
      setFormError("Unable to reach the authentication server. Try again.");
      setIsSubmitting(false);
    }
  }

  return (
    <Form
      method="post"
      className="flex flex-col gap-4"
      onSubmit={handleSubmit}
      validationBehavior="aria"
    >
      {formError ? (
        <Alert status="danger" role="alert">
          <Alert.Indicator />
          <Alert.Content>
            <Alert.Title>Sign in failed</Alert.Title>
            <Alert.Description>{formError}</Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}

      <TextField
        isRequired
        isDisabled={isSubmitting}
        isInvalid={Boolean(fieldErrors.email)}
        name="email"
        type="email"
        variant="secondary"
      >
        <Label htmlFor="sign-in-email">Email</Label>
        <Input
          id="sign-in-email"
          autoComplete="email"
          placeholder="you@company.com"
          value={email}
          onChange={(e) => {
            setEmail(e.target.value);
            if (fieldErrors.email) {
              setFieldErrors((prev) => ({ ...prev, email: undefined }));
            }
          }}
        />
        {fieldErrors.email ? (
          <FieldError>{fieldErrors.email}</FieldError>
        ) : null}
      </TextField>

      <TextField
        isRequired
        isDisabled={isSubmitting}
        isInvalid={Boolean(fieldErrors.password)}
        name="password"
        type="password"
        variant="secondary"
      >
        <Label htmlFor="sign-in-password">Password</Label>
        <Input
          id="sign-in-password"
          autoComplete="current-password"
          placeholder="Enter your password"
          value={password}
          onChange={(e) => {
            setPassword(e.target.value);
            if (fieldErrors.password) {
              setFieldErrors((prev) => ({ ...prev, password: undefined }));
            }
          }}
        />
        {fieldErrors.password ? (
          <FieldError>{fieldErrors.password}</FieldError>
        ) : null}
      </TextField>

      <Button
        type="submit"
        fullWidth
        isPending={isSubmitting}
        className="mt-1"
      >
        {({ isPending }) => (
          <>
            {isPending ? <Spinner color="current" size="sm" /> : null}
            {isPending ? "Signing in..." : "Sign in"}
          </>
        )}
      </Button>
    </Form>
  );
}
