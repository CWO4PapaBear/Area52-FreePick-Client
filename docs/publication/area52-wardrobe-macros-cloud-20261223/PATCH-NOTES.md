# Wardrobe combat pets and macro tooltips

- Adds missing combat pet models, including Crimson Muck, Darkshade Slime and Aquamarine Ooze. Some appearances use substitute models.
- Replacing an active permanent pet requires confirmation. Confirming permanently abandons it, including its training. Stabled pets are preserved.
- Removes Wooly Wendigo Set Cache from combat pets.


- Mangle (Bear), Mangle (Cat), Feral Charge - Bear, and Feral Charge - Cat each have their own VERIFIED status.
- Each learned variant can be Certified independently from its granted-ability row in Character Advancement. Certifying a parent or sibling does not certify the others.
- Covers all nine Mangle ranks in each form and both Feral Charge abilities. Existing tester certifications are preserved.
- This update repairs verification labels, eligibility and tooltip status resolution.

After release, close the game and use the launcher to update the client before reconnecting.

The supplied bare #showtooltip macro now routes title-only macro tooltips through the normal spell tooltip renderer. Literal spellbook lookup supports parenthesized names such as Rend (Carnage) and the currently learned rank. Standard and ElvUI action-slot bars use the same fix; icons and macro execution remain unchanged.
