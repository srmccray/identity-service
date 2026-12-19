Feature: Production SES Password Reset Email Delivery and Clickable Portal Links

  Scenario: Select SESEmailSender automatically when SES_SOURCE_EMAIL is configured and default to InMemoryEmailSender locally
    Given Settings with an empty "ses_source_email" versus a configured "ses_source_email"
    When "create_app" initializes the identity service without an explicit "email_sender" override
    Then the default local configuration uses "InMemoryEmailSender" and the configured configuration uses "SESEmailSender"

  Scenario: Format password reset emails with a clickable Hosted Portal reset link using the configured issuer
    Given an issuer URL "https://auth.stephenmccray.com/" and a password reset token
    When the password reset message formatter constructs the outbound email body
    Then the message body contains a properly URL-encoded "https://auth.stephenmccray.com/reset-password?token=..." link alongside the expiry notice
