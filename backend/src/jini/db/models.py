"""Registre des modèles : importe chaque module pour qu'Alembic voie toutes les tables."""

from jini.assets.models import (
    Asset,
    AssetAssignment,
    AssetConfirmation,
    AssetFile,
    AssetState,
)
from jini.audit.models import AuditEvent, AuditEventContext
from jini.bootstrap.models import BootstrapReview, BootstrapRun
from jini.budgets.models import BudgetAlert, DepartmentBudget
from jini.capital.import_models import CapitalImport, CapitalImportLine
from jini.capital.in_kind_models import InKindValuation, TransferApproval
from jini.capital.models import (
    CapitalLineVerification,
    CapitalMovement,
    CapitalMovementEvent,
    CapitalMovementFile,
    Shareholder,
)
from jini.capital.program_models import FundingRound, InvestmentProgram, ProgramPhase
from jini.circuits.models import CircuitRuleChange
from jini.commitments.models import (
    Commitment,
    CommitmentAmount,
    CommitmentEvent,
    CommitmentOccurrence,
    CommitmentReminder,
)
from jini.company_settings.models import SettingChange
from jini.db.base import Base
from jini.decisions.models import (
    Decision,
    DecisionAppointment,
    DecisionConfirmation,
    DecisionEffect,
    DecisionLink,
    DecisionParticipant,
    DecisionRoleRight,
)
from jini.demo.fixture_models import DemoFixtureRun, DemoFixtureStep
from jini.demo.models import DemoNote
from jini.dividends.models import DividendDistribution, DividendEvent, DividendLine
from jini.documents.models import GeneratedDocument, TemplateVersion
from jini.expenses.models import (
    Expense,
    ExpenseCategory,
    ExpenseEvent,
    ExpenseFile,
    ExpensePayment,
    ExpenseReminder,
    PayoutMethod,
)
from jini.factor_resets.models import (
    FactorReset,
    FactorResetConfirmation,
    FactorResetExecution,
)
from jini.files.models import FileLink, StoredFile
from jini.guide.models import NoticeAcknowledgement
from jini.identity.models import (
    CapacityAssignment,
    FunctionAssignment,
    LoginRequest,
    RoleRightChange,
    User,
    UserSession,
)
from jini.integrity.models import AnchorRequest, IntegrityAnchor
from jini.loans.models import CompanyLoan, LoanInterestReview, LoanInterestTerms, LoanRepayment
from jini.messaging.models import (
    Attachment,
    Conversation,
    ConversationState,
    Mention,
    Message,
    MessageReport,
    MessageVersion,
    MessagingPreference,
    Participant,
    Poll,
    PollOption,
    PollVote,
    PushSubscription,
    Reaction,
    ReportedMessage,
    SavedMessage,
    Team,
    TeamMember,
    ThreadState,
)
from jini.monthly.models import MonthlyReportNotice
from jini.objectives.models import (
    Objective,
    ObjectiveDepartment,
    ObjectiveEvent,
    ObjectiveItem,
)
from jini.organisation.models import Department, PersonPhoto, PersonProfile
from jini.partners.models import (
    Partner,
    PartnerComment,
    PartnerDepartment,
    PartnerSignature,
    PartnerStatusChange,
)
from jini.payroll.models import (
    EmploymentContract,
    PayrollItem,
    PayrollItemCancellation,
    Payslip,
)
from jini.people.models import SignupLink, SignupUse
from jini.reports.models import Report, ReportChange, ReportMessage, ReportReminder
from jini.revenues.models import Revenue
from jini.signatures.models import (
    SignatureCode,
    SignatureCodeAttempt,
    SignatureEvent,
    SignatureField,
    SignatureFieldValue,
    SignatureReminder,
    SignatureRequest,
    SignatureResult,
    SignatureSigner,
)
from jini.statutes.models import StatutoryChange, StatutoryChangeEvent
from jini.vault.models import (
    VaultAudience,
    VaultDocument,
    VaultExpiryNotice,
    VaultReadingConfirmation,
    VaultReadingNotice,
    VaultReadingRequest,
    VaultReadingTarget,
)

__all__ = [
    "AnchorRequest",
    "Asset",
    "AssetAssignment",
    "AssetConfirmation",
    "AssetFile",
    "AssetState",
    "Attachment",
    "AuditEvent",
    "AuditEventContext",
    "Base",
    "BootstrapReview",
    "BootstrapRun",
    "BudgetAlert",
    "CapacityAssignment",
    "CapitalImport",
    "CapitalImportLine",
    "CapitalLineVerification",
    "CapitalMovement",
    "CapitalMovementEvent",
    "CapitalMovementFile",
    "CircuitRuleChange",
    "Commitment",
    "CommitmentAmount",
    "CommitmentEvent",
    "CommitmentOccurrence",
    "CommitmentReminder",
    "CompanyLoan",
    "Conversation",
    "ConversationState",
    "Decision",
    "DecisionAppointment",
    "DecisionConfirmation",
    "DecisionEffect",
    "DecisionLink",
    "DecisionParticipant",
    "DecisionRoleRight",
    "DemoFixtureRun",
    "DemoFixtureStep",
    "DemoNote",
    "Department",
    "DepartmentBudget",
    "DividendDistribution",
    "DividendEvent",
    "DividendLine",
    "EmploymentContract",
    "Expense",
    "ExpenseCategory",
    "ExpenseEvent",
    "ExpenseFile",
    "ExpensePayment",
    "ExpenseReminder",
    "FactorReset",
    "FactorResetConfirmation",
    "FactorResetExecution",
    "FileLink",
    "FunctionAssignment",
    "FundingRound",
    "GeneratedDocument",
    "InKindValuation",
    "IntegrityAnchor",
    "InvestmentProgram",
    "LoanInterestReview",
    "LoanInterestTerms",
    "LoanRepayment",
    "LoginRequest",
    "Mention",
    "Message",
    "MessageReport",
    "MessageVersion",
    "MessagingPreference",
    "MonthlyReportNotice",
    "NoticeAcknowledgement",
    "Objective",
    "ObjectiveDepartment",
    "ObjectiveEvent",
    "ObjectiveItem",
    "Participant",
    "Partner",
    "PartnerComment",
    "PartnerDepartment",
    "PartnerSignature",
    "PartnerStatusChange",
    "PayoutMethod",
    "PayrollItem",
    "PayrollItemCancellation",
    "Payslip",
    "PersonPhoto",
    "PersonProfile",
    "Poll",
    "PollOption",
    "PollVote",
    "ProgramPhase",
    "PushSubscription",
    "Reaction",
    "Report",
    "ReportChange",
    "ReportMessage",
    "ReportReminder",
    "ReportedMessage",
    "Revenue",
    "RoleRightChange",
    "SavedMessage",
    "SettingChange",
    "Shareholder",
    "SignatureCode",
    "SignatureCodeAttempt",
    "SignatureEvent",
    "SignatureField",
    "SignatureFieldValue",
    "SignatureReminder",
    "SignatureRequest",
    "SignatureResult",
    "SignatureSigner",
    "SignupLink",
    "SignupUse",
    "StatutoryChange",
    "StatutoryChangeEvent",
    "StoredFile",
    "Team",
    "TeamMember",
    "TemplateVersion",
    "ThreadState",
    "TransferApproval",
    "User",
    "UserSession",
    "VaultAudience",
    "VaultDocument",
    "VaultExpiryNotice",
    "VaultReadingConfirmation",
    "VaultReadingNotice",
    "VaultReadingRequest",
    "VaultReadingTarget",
]
