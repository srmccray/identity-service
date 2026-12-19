Feature: WebAuthn Passkeys and TOTP MFA step-up (US-0009)

  Scenario: Enroll and authenticate with a TOTP MFA factor inside the Hosted Portal
    Given Elena enrolls a TOTP factor on her account
    When Elena signs in and completes the second-factor challenge
    Then the issued EdDSA token includes "amr" containing "otp"
    And invalid or replayed TOTP codes are rejected with 401 Unauthorized
