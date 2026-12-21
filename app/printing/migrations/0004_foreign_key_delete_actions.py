# Generated manually to encode the approved foreign-key delete actions.

from django.db import migrations


class Migration(migrations.Migration):
    dependencies = (("printing", "0003_alter_label_metadata_version"),)

    operations = (
        migrations.RunSQL(
            sql="""
            ALTER TABLE "labels"
            DROP CONSTRAINT "labels_created_by_id_a00518e2_fk_auth_user_id",
            ADD CONSTRAINT "labels_created_by_id_a00518e2_fk_auth_user_id"
                FOREIGN KEY ("created_by_id") REFERENCES "auth_user" ("id")
                ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED
            """,
            reverse_sql="""
            ALTER TABLE "labels"
            DROP CONSTRAINT "labels_created_by_id_a00518e2_fk_auth_user_id",
            ADD CONSTRAINT "labels_created_by_id_a00518e2_fk_auth_user_id"
                FOREIGN KEY ("created_by_id") REFERENCES "auth_user" ("id")
                DEFERRABLE INITIALLY DEFERRED
            """,
        ),
        migrations.RunSQL(
            sql="""
            ALTER TABLE "print_jobs"
            DROP CONSTRAINT "print_jobs_label_id_3432c501_fk_labels_id",
            ADD CONSTRAINT "print_jobs_label_id_3432c501_fk_labels_id"
                FOREIGN KEY ("label_id") REFERENCES "labels" ("id")
                ON DELETE RESTRICT
            """,
            reverse_sql="""
            ALTER TABLE "print_jobs"
            DROP CONSTRAINT "print_jobs_label_id_3432c501_fk_labels_id",
            ADD CONSTRAINT "print_jobs_label_id_3432c501_fk_labels_id"
                FOREIGN KEY ("label_id") REFERENCES "labels" ("id")
                DEFERRABLE INITIALLY DEFERRED
            """,
        ),
        migrations.RunSQL(
            sql="""
            ALTER TABLE "print_jobs"
            DROP CONSTRAINT "print_jobs_printer_id_3b81f31d_fk_printers_id",
            ADD CONSTRAINT "print_jobs_printer_id_3b81f31d_fk_printers_id"
                FOREIGN KEY ("printer_id") REFERENCES "printers" ("id")
                ON DELETE RESTRICT
            """,
            reverse_sql="""
            ALTER TABLE "print_jobs"
            DROP CONSTRAINT "print_jobs_printer_id_3b81f31d_fk_printers_id",
            ADD CONSTRAINT "print_jobs_printer_id_3b81f31d_fk_printers_id"
                FOREIGN KEY ("printer_id") REFERENCES "printers" ("id")
                DEFERRABLE INITIALLY DEFERRED
            """,
        ),
        migrations.RunSQL(
            sql="""
            ALTER TABLE "print_jobs"
            DROP CONSTRAINT "print_jobs_reprint_of_id_0ca10c88_fk_print_jobs_id",
            ADD CONSTRAINT "print_jobs_reprint_of_id_0ca10c88_fk_print_jobs_id"
                FOREIGN KEY ("reprint_of_id") REFERENCES "print_jobs" ("id")
                ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED
            """,
            reverse_sql="""
            ALTER TABLE "print_jobs"
            DROP CONSTRAINT "print_jobs_reprint_of_id_0ca10c88_fk_print_jobs_id",
            ADD CONSTRAINT "print_jobs_reprint_of_id_0ca10c88_fk_print_jobs_id"
                FOREIGN KEY ("reprint_of_id") REFERENCES "print_jobs" ("id")
                DEFERRABLE INITIALLY DEFERRED
            """,
        ),
        migrations.RunSQL(
            sql="""
            ALTER TABLE "print_jobs"
            DROP CONSTRAINT "print_jobs_requested_by_id_be37966d_fk_auth_user_id",
            ADD CONSTRAINT "print_jobs_requested_by_id_be37966d_fk_auth_user_id"
                FOREIGN KEY ("requested_by_id") REFERENCES "auth_user" ("id")
                ON DELETE SET NULL DEFERRABLE INITIALLY DEFERRED
            """,
            reverse_sql="""
            ALTER TABLE "print_jobs"
            DROP CONSTRAINT "print_jobs_requested_by_id_be37966d_fk_auth_user_id",
            ADD CONSTRAINT "print_jobs_requested_by_id_be37966d_fk_auth_user_id"
                FOREIGN KEY ("requested_by_id") REFERENCES "auth_user" ("id")
                DEFERRABLE INITIALLY DEFERRED
            """,
        ),
        migrations.RunSQL(
            sql="""
            ALTER TABLE "print_events"
            DROP CONSTRAINT "print_events_print_job_id_558a772d_fk_print_jobs_id",
            ADD CONSTRAINT "print_events_print_job_id_558a772d_fk_print_jobs_id"
                FOREIGN KEY ("print_job_id") REFERENCES "print_jobs" ("id")
                ON DELETE RESTRICT
            """,
            reverse_sql="""
            ALTER TABLE "print_events"
            DROP CONSTRAINT "print_events_print_job_id_558a772d_fk_print_jobs_id",
            ADD CONSTRAINT "print_events_print_job_id_558a772d_fk_print_jobs_id"
                FOREIGN KEY ("print_job_id") REFERENCES "print_jobs" ("id")
                DEFERRABLE INITIALLY DEFERRED
            """,
        ),
    )
