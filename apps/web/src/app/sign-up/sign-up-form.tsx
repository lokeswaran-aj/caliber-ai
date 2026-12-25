"use client";

import { authClient } from "@/lib/auth-client";
import {
  Alert,
  Button,
  Description,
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
  name?: string;
  email?: string;
  password?: string;
}

const MIN_PASSWORD_LENGTH = 8;

export function SignUpForm() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fieldErrors, setFieldErrors] = useState<FieldErrors>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);

    const trimmedName = name.trim();
    const trimmedEmail = email.trim();
    const nextErrors: FieldErrors = {};

    if (!trimmedName) {
      nextErrors.name = "Enter your full name.";
    }
    if (!trimmedEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(trimmedEmail)) {
      nextErrors.email = "Enter a valid email address.";
    }
    if (password.length < MIN_PASSWORD_LENGTH) {
      nextErrors.password = `Password must be at least ${MIN_PASSWORD_LENGTH} characters.`;
    }

    if (Object.keys(nextErrors).length > 0) {
      setFieldErrors(nextErrors);
      return;
    }

    setFieldErrors({});
    setIsSubmitting(true);

    try {
      const { error } = await authClient.signUp.email({
        name: trimmedName,
        email: trimmedEmail,
        password,
      });

      if (error) {
        setFormError(
          error.message ?? "Could not create your account. Please try again.",
        );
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
            <Alert.Title>Account creation failed</Alert.Title>
            <Alert.Description>{formError}</Alert.Description>
          </Alert.Content>
        </Alert>
      ) : null}

      <TextField
        isRequired
        isDisabled={isSubmitting}
        isInvalid={Boolean(fieldErrors.name)}
        name="name"
        variant="secondary"
      >
        <Label htmlFor="sign-up-name">Full name</Label>
        <Input
          id="sign-up-name"
          autoComplete="name"
          placeholder="Ada Lovelace"
          value={name}
          onChange={(e) => {
            setName(e.target.value);
            if (fieldErrors.name) {
              setFieldErrors((prev) => ({ ...prev, name: undefined }));
            }
          }}
        />
        {fieldErrors.name ? <FieldError>{fieldErrors.name}</FieldError> : null}
      </TextField>

      <TextField
        isRequired
        isDisabled={isSubmitting}
        isInvalid={Boolean(fieldErrors.email)}
        name="email"
        type="email"
        variant="secondary"
      >
        <Label htmlFor="sign-up-email">Email</Label>
        <Input
          id="sign-up-email"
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
        <Label htmlFor="sign-up-password">Password</Label>
        <Input
          id="sign-up-password"
          autoComplete="new-password"
          placeholder="Create a password"
          value={password}
          onChange={(e) => {
            setPassword(e.target.value);
            if (fieldErrors.password) {
              setFieldErrors((prev) => ({ ...prev, password: undefined }));
            }
          }}
        />
        <Description>
          Minimum {MIN_PASSWORD_LENGTH} characters.
        </Description>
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
            {isPending ? "Creating account..." : "Create account"}
          </>
        )}
      </Button>
    </Form>
  );
}
